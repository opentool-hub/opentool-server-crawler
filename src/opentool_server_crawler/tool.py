from __future__ import annotations

import asyncio
import concurrent.futures
import inspect
import threading
from pathlib import Path
from typing import Any, Callable, Protocol
from urllib.parse import urlparse

from opentool_python.json_loader import OpenToolJsonLoader
from opentool_python.opentool_server import CliTool, FunctionNotSupportedException, InvalidArgumentsException, OpenTool
from opentool_python.tool.exceptions import ToolBreakException


class AsyncCrawler(Protocol):
    async def __aenter__(self) -> "AsyncCrawler":
        ...

    async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        ...

    async def arun(self, url: str, config: Any = None) -> Any:
        ...


CrawlerFactory = Callable[..., AsyncCrawler]
ConfigFactory = Callable[[dict[str, Any]], Any]
CacheModeFactory = Callable[[str], Any]
DEFAULT_MAX_CHARS = 8000


class CrawlerTool(CliTool):
    def __init__(
        self,
        crawler_factory: CrawlerFactory | None = None,
        browser_config_factory: ConfigFactory | None = None,
        run_config_factory: ConfigFactory | None = None,
        cache_mode_factory: CacheModeFactory | None = None,
    ) -> None:
        self._crawler_factory = crawler_factory
        self._browser_config_factory = browser_config_factory
        self._run_config_factory = run_config_factory
        self._cache_mode_factory = cache_mode_factory
        self._headless = True
        self._browser_type = "chromium"
        self._timeout = 30000
        self._user_agent: str | None = None
        self._proxy: str | None = None
        self._max_concurrency = 4
        self._retries = 1
        self._allow_file_url = False
        self._verbose = False
        self._session: _CrawlerSession | None = None
        self._session_lock = threading.Lock()

    def init_args(self, args: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(args, dict):
            return args

        self._headless = _parse_bool(args.get("headless"), default=True)
        self._browser_type = _optional_str(args.get("browserType")) or "chromium"
        self._timeout = _optional_int(args.get("timeout"), default=30000)
        self._user_agent = _optional_str(args.get("userAgent"))
        self._proxy = _optional_str(args.get("proxy"))
        self._max_concurrency = _optional_int(args.get("maxConcurrency"), default=4)
        self._retries = _optional_int(args.get("retries"), default=1)
        if self._max_concurrency <= 0:
            raise ValueError("maxConcurrency must be greater than 0")
        if self._retries < 0:
            raise ValueError("retries must be greater than or equal to 0")
        self._allow_file_url = _parse_bool(args.get("allowFileUrl"), default=False)
        self._verbose = _parse_bool(args.get("verbose"), default=False)
        return args

    def init(self) -> None:
        # Start only the inexpensive event-loop thread here. Chromium remains lazy,
        # so the HTTP server can bind immediately, and is then reused across calls.
        self._get_session().start()

    def dispose(self) -> None:
        with self._session_lock:
            session = self._session
            self._session = None
        if session is not None:
            session.close()

    def call(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        if name not in {"crawl", "crawl_many"}:
            return FunctionNotSupportedException(function_name=name).to_json()
        if not isinstance(arguments, dict):
            return InvalidArgumentsException(arguments=arguments).to_json()

        try:
            if name == "crawl":
                return self._run_coro(self._crawl(arguments))
            return self._run_coro(self._crawl_many(arguments))
        except ValueError as exc:
            return {"code": 400, "message": str(exc)}
        except Exception as exc:  # pylint: disable=broad-except
            return ToolBreakException(message=str(exc)).to_json()

    def load(self) -> OpenTool | None:
        json_path = Path(__file__).resolve().parent / "crawler_tool.json"
        return OpenToolJsonLoader().load_from_file(str(json_path))

    async def _crawl(self, arguments: dict[str, Any]) -> dict[str, Any]:
        url = _required_str(arguments, "url")
        self._validate_url(url)
        max_chars = _optional_int(arguments.get("maxChars"), default=DEFAULT_MAX_CHARS)
        browser_config = self._build_browser_config()
        run_config = self._build_run_config(arguments)

        result = await self._get_session(browser_config).crawl(url, run_config, retries=self._retries)
        return _normalize_result(result, fallback_url=url, max_chars=max_chars, arguments=arguments)

    async def _crawl_many(self, arguments: dict[str, Any]) -> dict[str, Any]:
        urls = _required_str_list(arguments, "urls")
        for url in urls:
            self._validate_url(url)

        max_chars = _optional_int(arguments.get("maxChars"), default=DEFAULT_MAX_CHARS)
        max_concurrency = _optional_int(arguments.get("maxConcurrency"), default=self._max_concurrency)
        if max_concurrency <= 0:
            raise ValueError("maxConcurrency must be greater than 0")

        browser_config = self._build_browser_config()
        run_config = self._build_run_config(arguments)
        session = self._get_session(browser_config)
        batch_limit = asyncio.Semaphore(min(max_concurrency, self._max_concurrency))

        async def crawl_one(next_url: str) -> dict[str, Any]:
            async with batch_limit:
                try:
                    raw_result = await session.crawl(next_url, run_config, retries=self._retries)
                    return _normalize_result(
                        raw_result,
                        fallback_url=next_url,
                        max_chars=max_chars,
                        arguments=arguments,
                    )
                except Exception as exc:  # Keep one bad URL from failing the whole batch.
                    return _failed_result(next_url, exc)

        results = await asyncio.gather(*(crawl_one(url) for url in urls))
        failed = sum("error" in result for result in results)
        return {
            "results": results,
            "metadata": {
                "requested": len(urls),
                "succeeded": len(results) - failed,
                "failed": failed,
            },
        }

    def _get_session(self, browser_config: Any | None = None) -> "_CrawlerSession":
        with self._session_lock:
            if self._session is None:
                if browser_config is None:
                    browser_config = self._build_browser_config()
                self._session = _CrawlerSession(
                    lambda: self._build_crawler(browser_config),
                    max_concurrency=self._max_concurrency,
                )
            return self._session

    def _build_crawler(self, browser_config: Any) -> AsyncCrawler:
        factory = self._crawler_factory or _default_crawler_factory
        return factory(config=browser_config)

    def _build_browser_config(self) -> Any:
        kwargs: dict[str, Any] = {
            "browser_type": self._browser_type,
            "headless": self._headless,
            "verbose": self._verbose,
        }
        if self._user_agent:
            kwargs["user_agent"] = self._user_agent
        if self._proxy:
            kwargs["proxy"] = self._proxy

        factory = self._browser_config_factory or _default_browser_config_factory
        return factory(kwargs)

    def _build_run_config(self, arguments: dict[str, Any]) -> Any:
        timeout = _optional_int(arguments.get("timeout"), default=self._timeout)
        if timeout <= 0:
            raise ValueError("timeout must be greater than 0")

        kwargs: dict[str, Any] = {
            "cache_mode": self._cache_mode(arguments.get("cacheMode", "bypass")),
            "page_timeout": timeout,
            "verbose": self._verbose,
        }
        _set_optional(kwargs, "wait_for", arguments.get("waitFor"))
        _set_optional(kwargs, "js_code", arguments.get("jsCode"))
        _set_optional(kwargs, "css_selector", arguments.get("cssSelector"))
        _set_optional(kwargs, "word_count_threshold", arguments.get("wordCountThreshold"), coerce=_optional_int)

        factory = self._run_config_factory or _default_run_config_factory
        return factory(kwargs)

    def _cache_mode(self, value: Any) -> Any:
        text = _optional_str(value) or "bypass"
        if text.lower() not in {"enabled", "bypass", "disabled", "read_only", "write_only"}:
            raise ValueError("cacheMode must be one of enabled, bypass, disabled, read_only, or write_only")
        factory = self._cache_mode_factory or _default_cache_mode_factory
        return factory(text)

    def _validate_url(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme in {"http", "https"} and parsed.netloc:
            return
        if self._allow_file_url and parsed.scheme == "file":
            return
        raise ValueError("url must be an http or https URL")

    def _run_coro(self, coro: Any) -> dict[str, Any]:
        return self._get_session().run(coro)


class _CrawlerSession:
    """Own one crawler and its event loop for the lifetime of the server."""

    def __init__(self, crawler_factory: Callable[[], AsyncCrawler], *, max_concurrency: int) -> None:
        self._crawler_factory = crawler_factory
        self._max_concurrency = max_concurrency
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._start_lock = threading.Lock()
        self._ready = threading.Event()
        self._crawler: AsyncCrawler | None = None
        self._crawler_lock: asyncio.Lock | None = None
        self._semaphore: asyncio.Semaphore | None = None

    def start(self) -> None:
        with self._start_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._ready.clear()
            self._thread = threading.Thread(target=self._run_loop, name="crawler-event-loop", daemon=True)
            self._thread.start()
        if not self._ready.wait(timeout=5):
            raise RuntimeError("crawler event loop failed to start")

    def run(self, coro: Any) -> Any:
        self.start()
        loop = self._loop
        if loop is None:
            raise RuntimeError("crawler event loop is unavailable")
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        try:
            return future.result()
        except concurrent.futures.CancelledError as exc:
            raise RuntimeError("crawler request was cancelled") from exc

    async def crawl(self, url: str, config: Any, *, retries: int) -> Any:
        crawler = await self._ensure_crawler()
        semaphore = self._semaphore
        if semaphore is None:
            raise RuntimeError("crawler concurrency limiter is unavailable")
        async with semaphore:
            last_result: Any = None
            for attempt in range(retries + 1):
                try:
                    last_result = await crawler.arun(url=url, config=config)
                    if bool(_attr(last_result, "success", True)):
                        return last_result
                except Exception:
                    if attempt >= retries:
                        raise
                if attempt < retries:
                    await asyncio.sleep(0.25 * (2**attempt))
            return last_result

    async def _ensure_crawler(self) -> AsyncCrawler:
        if self._crawler is not None:
            return self._crawler
        lock = self._crawler_lock
        if lock is None:
            raise RuntimeError("crawler session is not initialized")
        async with lock:
            if self._crawler is None:
                crawler = self._crawler_factory()
                self._crawler = await crawler.__aenter__()
            return self._crawler

    def close(self) -> None:
        loop = self._loop
        thread = self._thread
        if loop is None or thread is None:
            return
        try:
            asyncio.run_coroutine_threadsafe(self._close_crawler(), loop).result(timeout=15)
        finally:
            loop.call_soon_threadsafe(loop.stop)
            thread.join(timeout=5)
            self._loop = None
            self._thread = None

    async def _close_crawler(self) -> None:
        crawler = self._crawler
        self._crawler = None
        if crawler is not None:
            await crawler.__aexit__(None, None, None)

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._crawler_lock = asyncio.Lock()
        self._semaphore = asyncio.Semaphore(self._max_concurrency)
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            loop.close()


def _default_crawler_factory(**kwargs: Any) -> AsyncCrawler:
    from crawl4ai import AsyncWebCrawler

    return AsyncWebCrawler(**kwargs)


def _default_browser_config_factory(kwargs: dict[str, Any]) -> Any:
    from crawl4ai import BrowserConfig

    return BrowserConfig(**kwargs)


def _default_run_config_factory(kwargs: dict[str, Any]) -> Any:
    from crawl4ai import CrawlerRunConfig

    return CrawlerRunConfig(**kwargs)


def _default_cache_mode_factory(value: str) -> Any:
    from crawl4ai import CacheMode

    return getattr(CacheMode, value.upper())


def _normalize_result(
    result: Any,
    *,
    fallback_url: str,
    max_chars: int | None,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    success = bool(_attr(result, "success", True))
    if not success:
        message = _optional_str(_attr(result, "error_message", None)) or f"Failed to crawl URL: {fallback_url}"
        raise ValueError(message)

    markdown = _stringify_markdown(_attr(result, "markdown", ""))
    original_markdown_chars = len(markdown)
    truncated = False
    if max_chars is not None:
        if max_chars < 0:
            raise ValueError("maxChars must be greater than or equal to 0")
        truncated = len(markdown) > max_chars
        markdown = markdown[:max_chars]

    url = str(_attr(result, "url", fallback_url) or fallback_url)
    status_code = _attr(result, "status_code", None)
    payload = {
        "url": url,
        "markdown": markdown,
        "metadata": {
            "statusCode": int(status_code) if status_code is not None else None,
            "markdownChars": original_markdown_chars,
            "returnedMarkdownChars": len(markdown),
            "truncated": truncated,
        },
    }
    if _parse_bool(arguments.get("includeExtractedContent"), default=False):
        payload["extractedContent"] = _attr(result, "extracted_content", None)
    if _parse_bool(arguments.get("includeLinks"), default=False):
        payload["links"] = _attr(result, "links", None) or {}
    if _parse_bool(arguments.get("includeMedia"), default=False):
        payload["media"] = _attr(result, "media", None) or {}
    if _parse_bool(arguments.get("includeHtml"), default=False):
        payload["html"] = _attr(result, "html", None)
    if _parse_bool(arguments.get("includeCleanedHtml"), default=False):
        payload["cleanedHtml"] = _attr(result, "cleaned_html", None)
    return payload


def _failed_result(url: str, exc: BaseException) -> dict[str, Any]:
    return {
        "url": url,
        "markdown": "",
        "error": str(exc),
        "metadata": {
            "statusCode": None,
            "markdownChars": 0,
            "returnedMarkdownChars": 0,
            "truncated": False,
        },
    }


def _stringify_markdown(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    for attr in ("fit_markdown", "raw_markdown", "markdown"):
        nested = getattr(value, attr, None)
        if isinstance(nested, str):
            return nested
    return str(value)


def _attr(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _set_optional(
    kwargs: dict[str, Any],
    name: str,
    value: Any,
    *,
    coerce: Callable[..., Any] | None = None,
) -> None:
    if value is None:
        return
    if coerce is None:
        text = _optional_str(value)
        if text is not None:
            kwargs[name] = text
        return
    if len(inspect.signature(coerce).parameters) == 1:
        kwargs[name] = coerce(value)
    else:
        kwargs[name] = coerce(value, default=None)


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _required_str(arguments: dict[str, Any], key: str) -> str:
    value = _optional_str(arguments.get(key))
    if value is None:
        raise ValueError(f"{key} is required")
    return value


def _required_str_list(arguments: dict[str, Any], key: str) -> list[str]:
    value = arguments.get(key)
    if not isinstance(value, list) or not value:
        raise ValueError(f"{key} must be a non-empty array")
    items = [_optional_str(item) for item in value]
    if any(item is None for item in items):
        raise ValueError(f"{key} must contain only non-empty strings")
    return [str(item) for item in items]


def _optional_int(value: Any, default: int | None = None) -> int | None:
    if value is None:
        return default
    if isinstance(value, bool):
        raise ValueError("integer value cannot be boolean")
    return int(value)


def _parse_bool(value: Any, *, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "on"}:
        return True
    if text in {"0", "false", "no", "n", "off"}:
        return False
    return default
