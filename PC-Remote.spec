# Builds dist/PC Remote.exe:  python -m PyInstaller PC-Remote.spec
from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                 VarFileInfo, VarStruct, VSVersionInfo)
import os

version = os.environ.get("VERSION", "0.0.0").lstrip("v")
numbers = tuple(int(n) for n in (version.split("-")[0] + ".0.0.0").split(".")[:4])

a = Analysis(
    ["app/launcher.py"],
    pathex=["app"],
    datas=[("app/index.html", "."), ("app/setup.html", "."),
           ("app/themes.js", "."), ("app/effects.js", "."), ("app/glass.js", "."), ("app/icon.png", "."), ("app/theme-details.css", "."), ("app/screen.js", "."), ("app/wide.css", "."), ("CHANGELOG.md", ".")],
    hiddenimports=["server", "serve", "tray", "pair", "setup_pc", "one_window", "client", "certmaker", "paths", "phones", "screen", "com", "hdr", "sound", "updater", "pystray._win32",
                   "pynput.keyboard._win32", "pynput.mouse._win32", *collect_submodules("uvicorn"),
                   *collect_submodules("websockets")],
    excludes=["numpy", "pytest", "setuptools", "pip"],
)
exe = EXE(
    PYZ(a.pure), a.scripts, a.binaries, a.datas,
    name="PC Remote", icon="assets/icon.ico", console=False, upx=False,
    version=VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[StringFileInfo([StringTable("040904B0", [
                  StringStruct("ProductName", "PC Remote"), StringStruct("FileDescription", "PC Remote"),
                  StringStruct("ProductVersion", version), StringStruct("FileVersion", version),
                  StringStruct("OriginalFilename", "PC Remote.exe")])]),
              VarFileInfo([VarStruct("Translation", [1033, 1200])])]),
)
