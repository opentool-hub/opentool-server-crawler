from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from opentool_server_crawler.runtime import configure_bundled_browser_path
from opentool_server_crawler.tool import CrawlerTool


@dataclass
class FakeResult:
    url: str
    markdown: str
    success: bool = True
    html: str = "<html></html>"
    cleaned_html: str = "<main></main>"
    extracted_content: str | None = "{\"title\":\"Example\"}"
    links: dict[str, Any] | None = None
    media: dict[str, Any] | None = None
    status_code: int = 200
    error_message: str | None = None


class FakeCrawler:
    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs

    async def __aenter__(self) -> "FakeCrawler":
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        return None

    async def arun(self, url: str, config: Any = None) -> FakeResult:
        if "fail" in url:
            return FakeResult(url=url, markdown="", success=False, error_message="crawl failed")
        return FakeResult(url=url, markdown=f"# Crawled\n\n{url}\n{config}")

    async def arun_many(self, urls: list[str], config: Any = None) -> list[FakeResult]:
        return [await self.arun(url, config=config) for url in urls]


def build_tool() -> CrawlerTool:
    tool = CrawlerTool(
        crawler_factory=FakeCrawler,
        browser_config_factory=lambda kwargs: {"browser": kwargs},
        run_config_factory=lambda kwargs: {"run": kwargs},
        cache_mode_factory=lambda value: value.upper(),
    )
    tool.init_args({"timeout": "1234", "maxConcurrency": "2"})
    return tool


def test_frozen_runtime_uses_browser_beside_executable(tmp_path: Path, monkeypatch: Any) -> None:
    executable = tmp_path / "opentool-server-crawler"
    browser_directory = tmp_path / "ms-playwright"
    browser_directory.mkdir()
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setattr("sys.executable", str(executable))

    configured_path = configure_bundled_browser_path()

    assert configured_path == browser_directory
    assert os.environ["PLAYWRIGHT_BROWSERS_PATH"] == str(browser_directory)


def test_tool_loads_functions() -> None:
    tool = build_tool()

    loaded = tool.load()

    assert loaded is not None
    assert [function.name for function in loaded.functions] == ["crawl", "crawl_many"]


def test_crawl_single_url_returns_only_core_fields_by_default() -> None:
    tool = build_tool()

    result = tool.call("crawl", {"url": "https://example.com", "cssSelector": "main"})

    assert sorted(result.keys()) == ["markdown", "metadata", "url"]
    assert result["url"] == "https://example.com"
    assert result["markdown"].startswith("# Crawled")
    assert result["metadata"]["statusCode"] == 200


def test_crawl_includes_optional_context_when_requested() -> None:
    tool = build_tool()

    result = tool.call(
        "crawl",
        {
            "url": "https://example.com",
            "includeExtractedContent": True,
            "includeLinks": True,
            "includeMedia": True,
        },
    )

    assert result["extractedContent"] == "{\"title\":\"Example\"}"
    assert result["links"] == {}
    assert result["media"] == {}


def test_crawl_includes_large_fields_when_requested() -> None:
    tool = build_tool()

    result = tool.call(
        "crawl",
        {"url": "https://example.com", "includeHtml": True, "includeCleanedHtml": True},
    )

    assert result["html"] == "<html></html>"
    assert result["cleanedHtml"] == "<main></main>"


def test_crawl_failure_returns_error() -> None:
    tool = build_tool()

    result = tool.call("crawl", {"url": "https://example.com/fail"})

    assert result["code"] == 400
    assert result["message"] == "crawl failed"


def test_crawl_rejects_non_http_url_by_default() -> None:
    tool = build_tool()

    result = tool.call("crawl", {"url": "file:///tmp/index.html"})

    assert result["code"] == 400
    assert "http or https" in result["message"]


def test_crawl_max_chars_truncates_markdown() -> None:
    tool = build_tool()

    result = tool.call("crawl", {"url": "https://example.com", "maxChars": 4})

    assert result["markdown"] == "# Cr"
    assert result["metadata"]["truncated"] is True
    assert result["metadata"]["returnedMarkdownChars"] == 4


def test_crawl_many_returns_summary() -> None:
    tool = build_tool()

    result = tool.call(
        "crawl_many",
        {"urls": ["https://example.com/a", "https://example.com/b"], "cacheMode": "disabled"},
    )

    assert [item["url"] for item in result["results"]] == ["https://example.com/a", "https://example.com/b"]
    assert result["metadata"] == {"requested": 2, "succeeded": 2, "failed": 0}


def test_crawl_many_isolates_failed_urls() -> None:
    tool = build_tool()

    result = tool.call(
        "crawl_many",
        {"urls": ["https://example.com/good", "https://example.com/fail"]},
    )

    assert result["results"][0]["url"] == "https://example.com/good"
    assert result["results"][1]["error"] == "crawl failed"
    assert result["metadata"] == {"requested": 2, "succeeded": 1, "failed": 1}


def test_browser_session_is_reused_and_disposed() -> None:
    lifecycle = {"created": 0, "entered": 0, "exited": 0}

    class CountingCrawler(FakeCrawler):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            lifecycle["created"] += 1

        async def __aenter__(self) -> "CountingCrawler":
            lifecycle["entered"] += 1
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
            lifecycle["exited"] += 1

    tool = CrawlerTool(
        crawler_factory=CountingCrawler,
        browser_config_factory=lambda kwargs: kwargs,
        run_config_factory=lambda kwargs: kwargs,
        cache_mode_factory=lambda value: value,
    )
    tool.init_args({})

    tool.call("crawl", {"url": "https://example.com/one"})
    tool.call("crawl", {"url": "https://example.com/two"})
    tool.dispose()

    assert lifecycle == {"created": 1, "entered": 1, "exited": 1}


def test_global_concurrency_limit_is_enforced() -> None:
    activity = {"active": 0, "peak": 0}

    class SlowCrawler(FakeCrawler):
        async def arun(self, url: str, config: Any = None) -> FakeResult:
            activity["active"] += 1
            activity["peak"] = max(activity["peak"], activity["active"])
            await asyncio.sleep(0.01)
            activity["active"] -= 1
            return FakeResult(url=url, markdown=url)

    tool = CrawlerTool(
        crawler_factory=SlowCrawler,
        browser_config_factory=lambda kwargs: kwargs,
        run_config_factory=lambda kwargs: kwargs,
        cache_mode_factory=lambda value: value,
    )
    tool.init_args({"maxConcurrency": 2})

    result = tool.call(
        "crawl_many",
        {"urls": [f"https://example.com/{index}" for index in range(6)], "maxConcurrency": 6},
    )
    tool.dispose()

    assert result["metadata"]["succeeded"] == 6
    assert activity["peak"] == 2


def test_unknown_function() -> None:
    tool = build_tool()

    result = tool.call("missing", {})

    assert result["code"] == 405


def test_invalid_arguments() -> None:
    tool = build_tool()

    result = tool.call("crawl", None)

    assert result["code"] == 400
