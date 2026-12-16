#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import pathlib
import shutil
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
BROWSER_BUILD_DIR = ROOT / ".playwright-browsers"


def venv_python() -> pathlib.Path:
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def run(args: list[str], *, quiet: bool = False, env: dict[str, str] | None = None) -> None:
    subprocess.run(
        args,
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL if quiet else None,
        check=True,
    )


def create_venv_if_needed(python: pathlib.Path) -> None:
    if python.exists():
        return
    venv.EnvBuilder(with_pip=True).create(VENV_DIR)


def install_bundled_browser(python: pathlib.Path) -> pathlib.Path:
    """Install the browser revision required by the resolved Playwright package."""
    BROWSER_BUILD_DIR.mkdir(parents=True, exist_ok=True)
    chromium_directory = expected_chromium_directory(python, BROWSER_BUILD_DIR, ROOT)
    executable = find_chromium_executable(chromium_directory)
    if executable:
        print(f"Reusing bundled Chromium: {executable}")
        clear_macos_quarantine(chromium_directory, ROOT)
        return chromium_directory

    browser_env = os.environ.copy()
    browser_env["PLAYWRIGHT_BROWSERS_PATH"] = str(BROWSER_BUILD_DIR)
    run(
        [str(python), "-m", "playwright", "install", "chromium", "--no-shell"],
        env=browser_env,
    )

    if not find_chromium_executable(chromium_directory):
        raise RuntimeError("Playwright completed without installing Chromium")
    return chromium_directory


def copy_bundled_browser(chromium_directory: pathlib.Path, destination: pathlib.Path) -> None:
    """Place Chromium next to the executable so dist/ is self-contained."""
    shutil.rmtree(destination, ignore_errors=True)
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        chromium_directory,
        destination / chromium_directory.name,
        symlinks=True,
        ignore=shutil.ignore_patterns("*.zip", "*.part", "*.tmp"),
    )
    clear_macos_quarantine(destination, ROOT)


_VCRT_DLLS = [
    "concrt140.dll",
    "msvcp140.dll",
    "msvcp140_1.dll",
    "msvcp140_2.dll",
    "vcomp140.dll",
    "vcruntime140.dll",
    "vcruntime140_1.dll",
]


def patch_vcrt_dlls(build_name: str) -> None:
    """Ensure all VC++ Redistributable DLLs are present in _internal.

    PyInstaller bundles vcruntime140.dll and msvcp140.dll but may miss
    indirect dependencies like concrt140.dll.  Copy any missing ones
    from the system so the bundle works on machines without VC++ Redist.
    """
    internal = ROOT / "dist" / build_name / "_internal"
    if not internal.is_dir():
        return
    existing = {f.name.lower() for f in internal.iterdir()}
    sys32 = pathlib.Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    for dll in _VCRT_DLLS:
        if dll.lower() in existing:
            continue
        src = sys32 / dll
        if src.exists():
            shutil.copy2(src, internal / dll)
            print(f"Patched missing VC++ DLL: {dll}")
def build_output_name(base_name: str) -> str:
    """onedir 模式下 --name 不需要 .exe 后缀，PyInstaller 自动处理。"""
    return base_name


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--name",
        default="opentool-server-crawler",
        help="Output executable base name. .exe is appended on Windows when missing.",
    )
    parser.add_argument(
        "--onefile",
        action="store_true",
        help="Build a single executable. It starts slower because it must unpack on every launch.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    build_name = build_output_name(str(args.name))

    python = venv_python()
    create_venv_if_needed(python)

    run([str(python), "-m", "pip", "install", "pyinstaller"], quiet=True)
    run([str(python), "-m", "pip", "install", "-e", "."], quiet=True)
    chromium_directory = install_bundled_browser(python)

    pyinstaller_env = os.environ.copy()
    pyinstaller_env["PYINSTALLER_CONFIG_DIR"] = str(ROOT / ".pyinstaller")
    add_data = os.pathsep.join(
        ["src/opentool_server_crawler/crawler_tool.json", "opentool_server_crawler"]
    )
    pyinstaller_args = [
        str(python),
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile" if args.onefile else "--onedir",
        "--additional-hooks-dir",
        "tool/pyinstaller_hooks",
        "--name",
        build_name,
        "--paths",
        "src",
        "--collect-submodules",
        "opentool_python",
        "--collect-data",
        "crawl4ai",
        # These are optional Crawl4AI features that this OpenTool does not expose.
        # Excluding them also prevents NLTK's runtime hook from importing SciPy
        # before the HTTP server can bind.
        "--exclude-module",
        "patchright",
        "--exclude-module",
        "playwright_stealth",
        "--exclude-module",
        "nltk",
        "--exclude-module",
        "scipy",
        "--exclude-module",
        "pytest",
        "--add-data",
        add_data,
        "src/entrypoint.py",
    ]
    run(
        pyinstaller_args,
        env=pyinstaller_env,
    )
    bundle_root = ROOT / "dist" if args.onefile else ROOT / "dist" / build_name
    if os.name == "nt" and not args.onefile:
        patch_vcrt_dlls(build_name)
    copy_bundled_browser(chromium_directory, bundle_root / "ms-playwright")

    executable = bundle_root / build_name
    print(f"Built standalone bundle: {executable.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
