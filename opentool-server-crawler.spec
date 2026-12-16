# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.hooks import collect_submodules

datas = [('src/opentool_server_crawler/crawler_tool.json', 'opentool_server_crawler')]
hiddenimports = []
datas += collect_data_files('crawl4ai')
hiddenimports += collect_submodules('opentool_python')


a = Analysis(
    ['src/entrypoint.py'],
    pathex=['src'],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=['tool/pyinstaller_hooks'],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['patchright', 'playwright_stealth', 'nltk', 'scipy', 'pytest'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='opentool-server-crawler',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='opentool-server-crawler',
)
