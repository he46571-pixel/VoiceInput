# -*- mode: python ; coding: utf-8 -*-
"""Single-file GUI installer bundling compressed VoiceInputLite-payload.zip."""

block_cipher = None

a = Analysis(
    ["installer_lite.py"],
    pathex=["."],
    binaries=[],
    datas=[("build/VoiceInputLite-payload.zip", ".")],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["numpy", "PIL", "pystray", "pyaudio", "keyboard", "faster_whisper", "ctranslate2", "av", "onnxruntime"],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="VoiceInputLite-Setup",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
