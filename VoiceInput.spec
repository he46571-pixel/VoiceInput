# -*- mode: python ; coding: utf-8 -*-
"""Clean PyInstaller --onedir spec for unified VoiceInput v2.0."""

import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

block_cipher = None

datas = []
binaries = []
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
]

# Bundle Silero VAD ONNX asset from faster_whisper (small ~2.3MB)
datas += collect_data_files("faster_whisper", includes=["assets/*.onnx"])

# Collect ctranslate2 / onnxruntime / tokenizers native libs safely
for pkg in ("ctranslate2", "onnxruntime"):
    try:
        binaries += collect_dynamic_libs(pkg)
    except Exception:
        pass

# Avoid bundling bloated unused packages
excludes = [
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
    "hf_xet",
]

a = Analysis(
    ["voice_typer.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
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
    name="VoiceInput",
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
    name="VoiceInput",
)
