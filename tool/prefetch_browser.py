#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import pathlib
import stat
import subprocess
import sys
import venv

try:
    from .browser_cache import (
        clear_macos_quarantine,
        expected_chromium_directory,
        find_chromium_executable,
    )
except ImportError:
    from browser_cache import (  # type: ignore[no-redef]
        clear_macos_quarantine,
        expected_chromium_directory,
        find_chromium_executable,
    )


ROOT = pathlib.Path(__file__).resolve().parents[1]
VENV_DIR = ROOT / ".venv"
BROWSER_DIR = ROOT / ".playwright-browsers"


def venv_python() -> pathlib.Path:
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def run(args: list[str], *, env: dict[str, str] | None = None) -> None:
    subprocess.run(args, cwd=ROOT, env=env, check=True)


def ensure_playwright(python: pathlib.Path) -> None:
    if not python.exists():
        print(f"Creating virtual environment: {VENV_DIR}")
        venv.EnvBuilder(with_pip=True).create(VENV_DIR)

    probe = subprocess.run(
        [str(python), "-c", "import playwright"],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if probe.returncode == 0:
        return

    print("Installing project dependencies (including Playwright)...")
    run([str(python), "-m", "pip", "install", "-e", "."])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download the Chromium files required by the standalone crawler build."
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Download Chromium again even when the matching revision is already present.",
    )
    parser.add_argument(
        "--with-deps",
        action="store_true",
        help="Also install Playwright OS dependencies (primarily for supported Linux systems).",
    )
    return parser.parse_args()


def directory_size(path: pathlib.Path) -> int:
    total = 0
    for item in path.rglob("*"):
        if item.is_symlink():
            continue
        item_stat = item.stat()
        if stat.S_ISREG(item_stat.st_mode):
            total += item_stat.st_size
    return total


def main() -> None:
    args = parse_args()
    python = venv_python()
    ensure_playwright(python)
    BROWSER_DIR.mkdir(parents=True, exist_ok=True)
    chromium_directory = expected_chromium_directory(python, BROWSER_DIR, ROOT)
    existing_executable = find_chromium_executable(chromium_directory)

    if existing_executable and not args.force and not args.with_deps:
        clear_macos_quarantine(chromium_directory, ROOT)
        print(f"Matching Chromium is already available: {existing_executable}")
        print("The next standalone build will reuse it without downloading any browser files.")
        return

    browser_env = os.environ.copy()
    browser_env["PLAYWRIGHT_BROWSERS_PATH"] = str(BROWSER_DIR)
    command = [str(python), "-m", "playwright", "install", "chromium", "--no-shell"]
    if args.force:
        command.append("--force")
    if args.with_deps:
        command.append("--with-deps")

    print(f"Downloading browser files to: {BROWSER_DIR}")
    run(command, env=browser_env)

    if not find_chromium_executable(chromium_directory):
        raise RuntimeError("Playwright completed without installing Chromium")

    size_mib = directory_size(chromium_directory) / (1024 * 1024)
    print(f"Browser cache ready: {chromium_directory} ({size_mib:.1f} MiB)")
    print("The next standalone build will reuse these files without downloading them again.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        print(f"Browser setup failed (exit code {exc.returncode}).", file=sys.stderr)
        raise SystemExit(exc.returncode) from exc
