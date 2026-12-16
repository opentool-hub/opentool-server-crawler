from __future__ import annotations

import os
import sys
from pathlib import Path


BROWSER_DIRECTORY_NAME = "ms-playwright"


def configure_bundled_browser_path() -> Path | None:
    """Point a frozen executable at the Chromium shipped beside it.

    onedir 模式下浏览器位于可执行文件同级的 ms-playwright/ 目录。
    按优先级依次检查以下位置:
      1. sys.executable 所在目录（onedir 模式下直接可用）
      2. sys._MEIPASS（onefile 模式的临时解压目录，作为兜底）
      3. 当前工作目录（daemon 可能将 cwd 设为产物目录）
    """
    configured_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if configured_path:
        resolved = Path(configured_path)
        if resolved.is_dir():
            return resolved

    if not getattr(sys, "frozen", False):
        return None

    candidates: list[Path] = []

    exe_dir = Path(sys.executable).resolve().parent
    candidates.append(exe_dir / BROWSER_DIRECTORY_NAME)

    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        candidates.append(Path(bundle_root) / BROWSER_DIRECTORY_NAME)

    cwd = Path.cwd()
    if cwd != exe_dir:
        candidates.append(cwd / BROWSER_DIRECTORY_NAME)

    for candidate in candidates:
        if candidate.is_dir():
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(candidate)
            return candidate

    searched = [str(c) for c in candidates]
    print(
        f"WARNING: Bundled browser directory '{BROWSER_DIRECTORY_NAME}' "
        f"not found in any of: {searched}",
        file=sys.stderr,
        flush=True,
    )
    return None
