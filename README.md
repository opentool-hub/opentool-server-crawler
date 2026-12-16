# OpenTool Server Crawler

OpenTool server for crawling web pages with [Crawl4AI](https://github.com/unclecode/crawl4ai).

## Functions

- `crawl`: crawl a single HTTP(S) URL and return LLM-friendly Markdown plus optional page artifacts.
- `crawl_many`: crawl multiple HTTP(S) URLs with one shared crawler session.

## Development

```bash
python -m pip install -e ".[test]"
pytest
```

## Run

```bash
opentool-server-crawler --opentoolServerPort 9627
```

For local source installs, install the Playwright browser once before running:

```bash
python -m playwright install chromium --no-shell
```

## Standalone build

Developers can download the large browser files ahead of time. The files are
cached under `.playwright-browsers/` and reused by subsequent builds:

```bash
python tool/prefetch_browser.py
```

On a supported Linux development machine, use
`python tool/prefetch_browser.py --with-deps` if Playwright's required system
packages also need to be installed.

### Manual browser download

The browser can also be prepared manually for offline builds. The URLs and
revision below match the Playwright version currently resolved by this project:

- [macOS ARM64 Chromium 1217](https://cdn.playwright.dev/builds/cft/147.0.7727.15/mac-arm64/chrome-mac-arm64.zip)
- [Windows x64 Chromium 1217](https://cdn.playwright.dev/builds/cft/147.0.7727.15/win64/chrome-win64.zip)

Place and extract the archive under `.playwright-browsers/chromium-1217/` so
the platform-specific executable has one of these exact paths:

```text
.playwright-browsers/chromium-1217/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing
.playwright-browsers/chromium-1217/chrome-win64/chrome.exe
```

The original ZIP may be kept at either of the following paths; standalone
builds exclude ZIP files automatically:

```text
.playwright-browsers/chromium-1217/chrome-mac-arm64.zip
.playwright-browsers/chromium-1217/chrome-win64.zip
```

On macOS, clear the download quarantine attribute after extracting manually:

```bash
xattr -dr com.apple.quarantine .playwright-browsers/chromium-1217
```

The build validates the revision required by the installed Playwright package.
When the matching platform executable is present, it skips browser downloads
entirely. FFmpeg is not copied into the standalone bundle. If Playwright is
upgraded, use `python -m playwright install --dry-run chromium --no-shell` to
obtain the new revision and official download URL before preparing the cache.

```bash
python tool/build_binary.py
```

The build installs the Chromium revision required by the resolved Playwright
dependency and produces a fast-starting, self-contained
`dist/opentool-server-crawler/` directory by default. Distribute the entire
directory, including both `opentool-server-crawler` (or the requested
executable name) and `ms-playwright/`. The target machine does not need Python,
Crawl4AI, Playwright, or a separate browser installation.

Use `python tool/build_binary.py --onefile` only when a single-file artifact is
required. It starts noticeably slower because it unpacks hundreds of MB on
every launch.

Useful server options:

- `--headless true`
- `--browserType chromium`
- `--timeout 30000`
- `--maxConcurrency 4`
- `--retries 1`
- `--allowFileUrl false`
- `--userAgent "..."` 
- `--proxy "http://127.0.0.1:7890"`
