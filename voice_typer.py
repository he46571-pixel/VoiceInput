# -*- coding: utf-8 -*-
"""Entrypoint for unified VoiceInput v2.0 with Windows single-instance mutex guard."""

from __future__ import annotations

import ctypes
import os
import sys

# Ensure project root is on path when running directly
_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_MUTEX_HANDLE = None


def _acquire_single_instance(name: str = "Local\\VoiceInput_SingleInstance_Mutex") -> bool:
    """Ensure only one VoiceInput instance runs at a time to avoid hotkey/mic conflicts."""
    global _MUTEX_HANDLE
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        return True
    _MUTEX_HANDLE = handle
    ERROR_ALREADY_EXISTS = 183
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        try:
            ctypes.windll.user32.MessageBoxW(
                None,
                "VoiceInput 已經在執行中。\n請檢查系統匣或懸浮膠囊，避免重複開啟搶佔熱鍵與麥克風。",
                "VoiceInput",
                0x40,  # MB_ICONINFORMATION
            )
        except Exception:
            pass
        return False
    return True


if __name__ == "__main__":
    if not _acquire_single_instance():
        sys.exit(0)
    from voiceinput.app import main

    main()
