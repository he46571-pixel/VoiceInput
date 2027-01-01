# -*- mode: python ; coding: utf-8 -*-
"""Ultra-light PyInstaller --onedir spec for VoiceInputLite (~54MB target, external ML runtime)."""

import os
import sys

block_cipher = None

# Include VC++ runtime DLLs + python3.dll (stable ABI required by tokenizers/protobuf in external runtime)
_vc_binaries = []
_sys32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
_search_dirs = [sys.base_prefix, _sys32, os.path.join("dist", "VoiceInput", "_internal")]
for _dll in ("python3.dll", "vcruntime140_1.dll", "msvcp140.dll", "msvcp140_1.dll"):
    for _d in _search_dirs:
        _p = os.path.join(_d, _dll)
        if os.path.isfile(_p):
            _vc_binaries.append((_p, "."))
            break

hiddenimports = [
    "voiceinput",
    "voiceinput.app",
    "voiceinput.config",
    "voiceinput.engines",
    "voiceinput.runtime",
    "voiceinput.text_ops",
    "voiceinput.themes",
    "voiceinput.typer",
    "voiceinput.vad",
    "voiceinput.visualizers",
    "pystray._win32",
    "PIL._tkinter_finder",
    # Stdlib modules used dynamically by external runtime (faster-whisper/huggingface_hub/httpx2/anyio)
    "asyncio",
    "concurrent",
    "concurrent.futures",
    "configparser",
    "difflib",
    "hmac",
    "html",
    "multiprocessing",
    "pkgutil",
    "secrets",
    "select",
    "sqlite3",
    "sysconfig",
    "tomllib",
    "unicodedata",
    "uuid",
]

# Externalize heavy ML inference libs (downloaded on-demand to Documents\VoiceTyper\runtime)
excludes = [
    "faster_whisper",
    "ctranslate2",
    "av",
    "onnxruntime",
    "tokenizers",
    "huggingface_hub",
    "hf_xet",
    "numpy",
    "torch",
    "torchaudio",
    "torchvision",
    "scipy",
    "matplotlib",
    "pandas",
    "pytest",
    "IPython",
    "jupyter",
    "notebook",
    "unittest",
    "pydoc",
    "tkinter.test",
    "test",
    "xmlrpc",
    "lib2to3",
]

a = Analysis(
    ["voice_typer.py"],
    pathex=["."],
    binaries=_vc_binaries,
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VoiceInputLite",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="VoiceInputLite",
)
