from __future__ import annotations

import sys

from opentool_python.opentool_server import CliArguments, OpenToolServer

from .runtime import configure_bundled_browser_path
from .tool import CrawlerTool


def build_cli_arguments(argv: list[str]) -> CliArguments:
    return (
        CliArguments(argv)
        .add_custom_option("headless", default="true", help="Run the browser in headless mode.")
        .add_custom_option("browserType", default="chromium", help="Browser type passed to Crawl4AI.")
        .add_custom_option("timeout", default="30000", help="Default per-page timeout in milliseconds.")
        .add_custom_option("userAgent", help="Optional browser user agent.")
        .add_custom_option("proxy", help="Optional proxy URL.")
        .add_custom_option("maxConcurrency", default="4", help="Default max concurrency for crawl_many.")
        .add_custom_option("retries", default="1", help="Retries after a failed page crawl.")
        .add_custom_option("allowFileUrl", default="false", help="Allow file:// URLs. Disabled by default.")
        .add_custom_option("verbose", default="false", help="Enable verbose Crawl4AI browser logs.")
    )


def main() -> None:
    configure_bundled_browser_path()
    cli_arguments = build_cli_arguments(sys.argv[1:])
    tool = CrawlerTool()
    server = OpenToolServer(cli_tool=tool, cli_arguments=cli_arguments)
    try:
        server.start()
    finally:
        tool.dispose()


if __name__ == "__main__":
    main()
