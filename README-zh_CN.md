# OpenTool 网页抓取服务

基于 [Crawl4AI](https://github.com/unclecode/crawl4ai) 的 OpenTool 网页抓取服务。

## 功能

- `crawl`：抓取单个 HTTP(S) 地址，返回适合大语言模型处理的 Markdown，以及可选的页面数据。
- `crawl_many`：在同一个抓取会话中批量抓取多个 HTTP(S) 地址。

## 开发

```bash
python -m pip install -e ".[test]"
pytest
```

## 运行

```bash
opentool-server-crawler --opentoolServerPort 9627
```

从源码运行时，需要先安装一次 Playwright 浏览器：

```bash
python -m playwright install chromium --no-shell
```

## 独立构建

开发者可以提前下载体积较大的浏览器文件。文件会缓存在
`.playwright-browsers/` 中，并由后续构建重复使用：

```bash
python tool/prefetch_browser.py
```

如果需要在受支持的 Linux 开发环境中同时安装 Playwright 所需的系统依赖，可执行：

```bash
python tool/prefetch_browser.py --with-deps
```

需要强制重新下载浏览器时，可执行：

```bash
python tool/prefetch_browser.py --force
```

### 手工下载浏览器

也可以手工准备浏览器，以便进行离线构建。以下下载地址和 revision 与本项目当前解析到的
Playwright 版本一致：

- [macOS ARM64 Chromium 1217](https://cdn.playwright.dev/builds/cft/147.0.7727.15/mac-arm64/chrome-mac-arm64.zip)
- [Windows x64 Chromium 1217](https://cdn.playwright.dev/builds/cft/147.0.7727.15/win64/chrome-win64.zip)

将压缩包放到 `.playwright-browsers/chromium-1217/` 下并解压。解压后的平台可执行文件
必须位于以下对应路径之一：

```text
.playwright-browsers/chromium-1217/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing
.playwright-browsers/chromium-1217/chrome-win64/chrome.exe
```

原始 ZIP 可以保留在以下位置，独立构建时会自动排除 ZIP 文件，不会把它们复制到
`dist/`：

```text
.playwright-browsers/chromium-1217/chrome-mac-arm64.zip
.playwright-browsers/chromium-1217/chrome-win64.zip
```

在 macOS 上手工解压后，需要清除下载文件的隔离属性：

```bash
xattr -dr com.apple.quarantine .playwright-browsers/chromium-1217
```

构建脚本会校验当前 Playwright 所需的 revision。只要对应平台的可执行文件完整存在，
构建就会完全跳过浏览器下载。FFmpeg 不会被复制到独立发行包中。如果以后升级了
Playwright，可先执行以下命令查看新的 revision 和官方下载地址，再准备缓存：

```bash
python -m playwright install --dry-run chromium --no-shell
```

浏览器文件准备完成后，执行构建：

```bash
python tool/build_binary.py
```

构建脚本会使用与当前 Playwright 依赖版本匹配的 Chromium，并默认生成启动更快的
`dist/opentool-server-crawler/` 目录。发布时必须复制整个目录，其中包括
`opentool-server-crawler`（或通过参数指定的可执行文件名）和
`ms-playwright/`。目标机器无需安装 Python、Crawl4AI、Playwright 或其他浏览器。

如果确实需要单文件产物，可以执行 `python tool/build_binary.py --onefile`；单文件模式
每次启动都需要先解压约数百 MB 的运行时，因此启动明显更慢。

## 常用服务参数

- `--headless true`
- `--browserType chromium`
- `--timeout 30000`
- `--maxConcurrency 4`
- `--retries 1`
- `--allowFileUrl false`
- `--userAgent "..."`
- `--proxy "http://127.0.0.1:7890"`
