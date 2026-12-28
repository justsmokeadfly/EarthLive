# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build spec for EarthLive.

Build with:
    pyinstaller EarthLive.spec

Produces a one-folder distribution at dist/EarthLive/ containing
EarthLive.exe plus all dependencies, which is faster to start and easier
to debug than a one-file build.
"""

import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, copy_metadata
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

block_cipher = None

project_root = Path(SPECPATH)


version = tomllib.loads((project_root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
numeric = (*map(int, version.split(".")), 0)
resource = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numeric, prodvers=numeric, fileType=1, flags=0),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "justsmokeadfly"),
            StringStruct("FileDescription", "EarthLive"),
            StringStruct("FileVersion", version),
            StringStruct("InternalName", "EarthLive"),
            StringStruct("OriginalFilename", "EarthLive.exe"),
            StringStruct("ProductName", "EarthLive"),
            StringStruct("ProductVersion", version),
        ])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)

a = Analysis(
    ["main.py"],
    pathex=[str(project_root)],
    binaries=[],
    datas=[
        *collect_data_files("sigstore", includes=["_store/*sigstore.dev/trusted_root.json"]),
        *copy_metadata("sigstore", recursive=True),
        (str(project_root / "assets" / "icon.png"), "assets"),
        (str(project_root / "assets" / "icon.ico"), "assets"),
    ],
    hiddenimports=[
        "customtkinter",
        "pystray._win32",
        "PIL._tkinter_finder",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="EarthLive",
    version=resource,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(project_root / "assets" / "icon.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="EarthLive",
)
