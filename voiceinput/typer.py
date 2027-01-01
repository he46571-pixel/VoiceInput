# -*- coding: utf-8 -*-
"""Safe text injection via Win32 SendInput (KEYEVENTF_UNICODE) with sequence-checked clipboard fallback."""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from typing import Optional

IS_WIN = sys.platform == "win32"

if IS_WIN:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_UNICODE = 0x0004
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", ctypes.c_ulong),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", ctypes.c_ulong),
            ("wParamL", ctypes.c_short),
            ("wParamH", ctypes.c_ushort),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("ki", KEYBDINPUT),
            ("mi", MOUSEINPUT),
            ("hi", HARDWAREINPUT),
        ]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("union", _INPUT_UNION)]

    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_bool
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.GetClipboardSequenceNumber.restype = ctypes.c_ulong


def send_unicode_text(text: str, chunk_size: int = 24) -> bool:
    """Inject text directly via Win32 SendInput without touching the clipboard."""
    if not IS_WIN or not text:
        return False
    try:
        utf16_bytes = text.encode("utf-16-le")
        code_units = [
            int.from_bytes(utf16_bytes[i : i + 2], "little")
            for i in range(0, len(utf16_bytes), 2)
        ]
        extra = ctypes.c_ulong(0)
        extra_ptr = ctypes.pointer(extra)

        for start in range(0, len(code_units), chunk_size):
            batch = code_units[start : start + chunk_size]
            arr = (INPUT * (len(batch) * 2))()
            idx = 0
            for cu in batch:
                arr[idx].type = INPUT_KEYBOARD
                arr[idx].union.ki = KEYBDINPUT(0, cu, KEYEVENTF_UNICODE, 0, extra_ptr)
                idx += 1
                arr[idx].type = INPUT_KEYBOARD
                arr[idx].union.ki = KEYBDINPUT(0, cu, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, extra_ptr)
                idx += 1
            sent = user32.SendInput(len(arr), arr, ctypes.sizeof(INPUT))
            if sent != len(arr):
                return False
            if start + chunk_size < len(code_units):
                time.sleep(0.008)
        return True
    except Exception:
        return False


def _clipboard_get_text() -> Optional[str]:
    """Return CF_UNICODETEXT if present, else None (never clobbers images/files)."""
    if not IS_WIN:
        return None
    if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return None
    if not user32.OpenClipboard(None):
        return None
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def _clipboard_set_text(text: str) -> bool:
    if not IS_WIN:
        return False
    encoded = (text + "\0").encode("utf-16-le")
    for _ in range(5):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        return False
    try:
        user32.EmptyClipboard()
        hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
        if not hmem:
            return False
        ptr = kernel32.GlobalLock(hmem)
        if not ptr:
            return False
        try:
            ctypes.memmove(ptr, encoded, len(encoded))
        finally:
            kernel32.GlobalUnlock(hmem)
        user32.SetClipboardData(CF_UNICODETEXT, hmem)
        return True
    finally:
        user32.CloseClipboard()


def _clipboard_clear() -> bool:
    if not IS_WIN:
        return False
    for _ in range(5):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        return False
    try:
        user32.EmptyClipboard()
        return True
    finally:
        user32.CloseClipboard()


def _has_non_text_clipboard() -> bool:
    """Detect if clipboard holds image/files/other non-unicode format without text."""
    if not IS_WIN:
        return False
    if not user32.OpenClipboard(None):
        return False
    try:
        has_any = user32.EnumClipboardFormats(0) != 0
        has_text = bool(user32.IsClipboardFormatAvailable(CF_UNICODETEXT))
        return has_any and not has_text
    finally:
        user32.CloseClipboard()


class SafeTyper:
    """Prefers SendInput (zero clipboard touch); falls back to guarded clipboard restore."""

    def __init__(self, keyboard_mod=None):
        self._keyboard = keyboard_mod
        self._lock = threading.Lock()
        self._restore_timer: Optional[threading.Timer] = None
        self._saved_text: Optional[str] = None
        self._saved_state: str = "empty"  # "text" | "empty" | "other"
        self._last_written_seq: Optional[int] = None

    def type_text(
        self,
        text: str,
        *,
        auto_enter_mode: str = "none",
        use_sendinput: bool = True,
        sendinput_max_len: int = 120,
    ) -> str:
        """Type text into focused window. Returns method used ('sendinput' or 'clipboard')."""
        if not text:
            return "none"

        method = "clipboard"
        # Use SendInput for short/single-line text OR when clipboard holds non-text data (e.g. screenshot)
        prefer_unicode = use_sendinput and (
            (len(text) <= sendinput_max_len and "\n" not in text and "\r" not in text)
            or _has_non_text_clipboard()
        )

        if prefer_unicode and send_unicode_text(text):
            method = "sendinput"
        else:
            self._paste_via_clipboard(text)

        self._send_auto_enter(auto_enter_mode)
        return method

    def _paste_via_clipboard(self, text: str) -> None:
        with self._lock:
            # Snapshot ONLY if no restore timer is currently pending (prevents rapid-speech race)
            if self._restore_timer is None:
                cur = _clipboard_get_text()
                if cur is not None:
                    self._saved_text = cur
                    self._saved_state = "text"
                elif _has_non_text_clipboard():
                    self._saved_text = None
                    self._saved_state = "other"
                else:
                    self._saved_text = None
                    self._saved_state = "empty"
            else:
                try:
                    self._restore_timer.cancel()
                except Exception:
                    pass
                self._restore_timer = None

            _clipboard_set_text(text)
            if IS_WIN:
                self._last_written_seq = user32.GetClipboardSequenceNumber()

        time.sleep(0.06)
        if self._keyboard is not None:
            self._keyboard.send("ctrl+v")

        with self._lock:
            timer = threading.Timer(0.28, self._restore_clipboard)
            timer.daemon = True
            self._restore_timer = timer
            timer.start()

    def _restore_clipboard(self) -> None:
        with self._lock:
            self._restore_timer = None
            state = self._saved_state
            saved = self._saved_text
            # Only restore/clear if the user has NOT copied anything else since our paste
            if IS_WIN and self._last_written_seq is not None:
                cur_seq = user32.GetClipboardSequenceNumber()
                if cur_seq != self._last_written_seq:
                    return
            self._saved_text = None
            self._saved_state = "empty"
        if state == "text" and saved is not None:
            _clipboard_set_text(saved)
        elif state == "empty":
            _clipboard_clear()

    def _send_auto_enter(self, mode: str) -> None:
        if self._keyboard is None or mode == "none":
            return
        time.sleep(0.06)
        if mode == "enter":
            self._keyboard.send("enter")
        elif mode == "shift_enter":
            self._keyboard.send("shift+enter")
        elif mode == "ctrl_enter":
            self._keyboard.send("ctrl+enter")
