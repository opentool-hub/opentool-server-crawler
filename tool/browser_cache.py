from __future__ import annotations

import pathlib
import subprocess
import sys


def expected_chromium_directory(
    python: pathlib.Path, browser_root: pathlib.Path, project_root: pathlib.Path
) -> pathlib.Path:
    script = """
import json
from pathlib import Path
import playwright

browsers_file = Path(playwright.__file__).resolve().parent / "driver" / "package" / "browsers.json"
browsers = json.loads(browsers_file.read_text(encoding="utf-8"))["browsers"]
print(next(browser["revision"] for browser in browsers if browser["name"] == "chromium"))
"""
    result = subprocess.run(
        [str(python), "-c", script],
        cwd=project_root,
        check=True,
        capture_output=True,
        text=True,
    )
    revision = result.stdout.strip()
    if not revision:
        raise RuntimeError("Could not determine the Chromium revision required by Playwright")
    return browser_root / f"chromium-{revision}"


def find_chromium_executable(chromium_directory: pathlib.Path) -> pathlib.Path | None:
    if sys.platform == "darwin":
        patterns = [
            "chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
        ]
    elif sys.platform == "win32":
        patterns = ["chrome-win*/chrome.exe"]
    else:
        patterns = ["chrome-linux*/chrome"]

    for pattern in patterns:
        for candidate in chromium_directory.glob(pattern):
            if candidate.is_file():
                return candidate
    return None


def clear_macos_quarantine(path: pathlib.Path, project_root: pathlib.Path) -> None:
    if sys.platform != "darwin":
        return
    subprocess.run(
        ["xattr", "-dr", "com.apple.quarantine", str(path)],
        cwd=project_root,
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
