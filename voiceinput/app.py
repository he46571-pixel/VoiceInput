# -*- coding: utf-8 -*-
"""Unified VoiceInput GUI application: floating glowing capsule + compact sidebar settings."""

from __future__ import annotations

import collections
import datetime
import json
import math
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

from .config import (
    APP_DIR,
    CONFIG_PATH,
    LOG_PATH,
    MODELS_DIR,
    append_log,
    ensure_dirs,
    load_config,
    save_config,
)
from .engines import EngineManager
from .runtime import RUNTIME_DIR, has_local_runtime
from .text_ops import detect_voice_command, process_text
from .themes import THEME_ORDER, THEMES, Theme, blend_hex, get_theme, theme_choices
from .typer import SafeTyper
from .vad import SileroStreamVAD
from .visualizers import VISUALIZERS, VisualizerRenderer

SAMPLE_RATE = 16000
CHUNK_SAMPLES = 512  # 32 ms, exact Silero VAD frame size
CAPSULE_W = 460
CAPSULE_H = 88

ENGINE_LABELS = [
    ("auto", "自動 (Google 3s → 本機 Whisper 備援)"),
    ("google", "Google 極速雲端 (3s 超時)"),
    ("whisper", "本機 faster-whisper (離線)"),
    ("winh", "Windows 內建語音 (Win+H)"),
]

MODEL_CHOICES = ["small", "base", "large-v3-turbo"]
HOTKEY_CHOICES = ["f9", "f8", "f7", "f6", "f12", "ctrl+f9", "alt+f9", "ctrl+shift+space"]
REPEAT_KEY_CHOICES = ["f10", "ctrl+f10", "alt+f10", "none"]
HISTORY_KEY_CHOICES = ["f11", "ctrl+f11", "alt+f11", "none"]
AI_STYLE_LABELS = [
    ("smart_polish", "智慧潤飾 (自動補句號)"),
    ("raw", "原始輸出 (不潤飾)"),
    ("meeting_bullet", "會議條列 (- 重點)"),
    ("business_email", "商務信件格式"),
]
AUTO_ENTER_LABELS = [
    ("none", "不自動送出"),
    ("enter", "Enter"),
    ("shift_enter", "Shift + Enter"),
    ("ctrl_enter", "Ctrl + Enter"),
]
VAD_MODES = ["none", "1.0s", "1.5s", "2.0s"]


def _draw_rounded_rect(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float, r: float, **kwargs) -> int:
    r = max(2.0, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    pts = [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kwargs)


def _list_input_devices() -> List[Tuple[int, str]]:
    devices: List[Tuple[int, str]] = [(-1, "系統預設麥克風")]
    try:
        import pyaudio

        pa = pyaudio.PyAudio()
        try:
            for i in range(pa.get_device_count()):
                info = pa.get_device_info_by_index(i)
                if int(info.get("maxInputChannels", 0)) > 0:
                    name = str(info.get("name", f"Device {i}")).strip()
                    devices.append((i, f"[{i}] {name}"))
        finally:
            pa.terminate()
    except Exception:
        pass
    return devices


def _read_history(limit: int = 120) -> List[str]:
    """Read only the tail of LOG_PATH using reverse block seeks (never reads full file)."""
    if not LOG_PATH.exists():
        return []
    chunk_size = 8192
    try:
        lines: List[bytes] = []
        with open(LOG_PATH, "rb") as f:
            f.seek(0, os.SEEK_END)
            pos = f.tell()
            buf = b""
            while pos > 0 and len(lines) <= limit:
                read_len = min(chunk_size, pos)
                pos -= read_len
                f.seek(pos)
                buf = f.read(read_len) + buf
                lines = buf.splitlines()
        decoded = [ln.decode("utf-8", errors="replace").rstrip("\r\n") for ln in lines if ln.strip()]
        return list(reversed(decoded[-limit:]))
    except Exception:
        return []


def _engine_badge_text(cfg: Dict[str, Any], engine_used: str = "") -> str:
    if engine_used and engine_used != "-":
        return engine_used
    eng = cfg.get("engine", "auto")
    if eng == "auto":
        return "Google→Whisper"
    if eng == "google":
        return "Google"
    if eng == "whisper":
        return f"Whisper({cfg.get('model_size', 'small')})"
    return "Win+H"


def _compute_rms_norm(pcm_int16: bytes, sensitivity: float = 1.4) -> float:
    import struct

    n = len(pcm_int16) // 2
    if n <= 0:
        return 0.0
    # Sample every 4th sample for fast UI volume tracking
    step = 4
    acc = 0.0
    cnt = 0
    for i in range(0, n, step):
        val = struct.unpack_from("<h", pcm_int16, i * 2)[0]
        acc += val * val
        cnt += 1
    if cnt == 0:
        return 0.0
    rms = math.sqrt(acc / cnt) / 32768.0
    # Map roughly [0.005, 0.25] -> [0, 1] with sensitivity boost
    norm = (rms * 5.2 * sensitivity)
    return max(0.0, min(1.0, norm))


def _safe_int(val: Any, min_v: int, max_v: int, default: int) -> int:
    try:
        n = int(str(val).strip())
        return max(min_v, min(max_v, n))
    except Exception:
        return default


def _safe_float(val: Any, min_v: float, max_v: float, default: float) -> float:
    try:
        f = float(str(val).strip())
        if math.isnan(f) or math.isinf(f):
            return default
        return max(min_v, min(max_v, f))
    except Exception:
        return default


class VoiceInputApp:
    """Main desktop application coordinating capsule, settings, tray, audio, and hotkeys."""

    def __init__(self, start_hidden: bool = False):
        ensure_dirs()
        self.cfg: Dict[str, Any] = load_config()
        self.theme: Theme = get_theme(self.cfg.get("theme", "cyber_dark"))
        self.viz = VisualizerRenderer()
        self.engines = EngineManager()
        self.typer: Optional[SafeTyper] = None
        self.keyboard = None
        self.vad: Optional[SileroStreamVAD] = None
        self.tray_icon = None

        self.ui_queue: "queue.Queue[Tuple[str, Any]]" = queue.Queue()
        self._state: str = "idle"  # idle | recording | transcribing | testing
        self._phase: float = 0.0
        self._volume: float = 0.0
        self._target_volume: float = 0.0
        self._status_text: str = f"長按或按 {self.cfg.get('hotkey', 'f9').upper()} 開始"
        self._partial_text: str = ""
        self._last_text: str = ""
        self._last_latency_ms: int = 0
        self._last_engine_label: str = ""
        self._recording_flag = threading.Event()
        self._stop_requested = threading.Event()
        self._shutdown_flag = threading.Event()
        self._hotkey_handles: List[Any] = []
        self._hook_handles: List[Any] = []
        self._audio_lock = threading.Lock()
        self._frames: List[bytes] = []
        self._drag_origin: Tuple[int, int] = (0, 0)
        self._drag_moved = False
        self._win_pos_timer: Optional[str] = None
        self._partial_busy = threading.Event()
        self._last_partial_ts = 0.0
        self._mic_devices: List[Tuple[int, str]] = [(-1, "系統預設麥克風")]
        self._ptt_active = False

        # Build Tk root as the floating capsule for instant startup
        self.root = tk.Tk()
        self.root.title("VoiceInput")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", float(self.cfg.get("opacity", 0.96)))
        self._apply_transparent_key()

        self._place_capsule()
        self.canvas = tk.Canvas(
            self.root,
            width=CAPSULE_W,
            height=CAPSULE_H,
            bg=self.theme.transparent_key,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)
        self._bind_capsule_events()
        self._build_context_menu()

        self.settings_win: Optional[SettingsWindow] = None

        if start_hidden:
            self.root.withdraw()

        # Paint initial frame immediately
        self._render_capsule()
        self.root.after(20, self._poll_ui_queue)
        self.root.after(33, self._animate_loop)

        # Defer heavy imports & registrations to background thread so launch is instant
        threading.Thread(target=self._background_init, daemon=True).start()

    def _apply_transparent_key(self) -> None:
        if sys.platform == "win32":
            try:
                self.root.attributes("-transparentcolor", self.theme.transparent_key)
                self.root.configure(bg=self.theme.transparent_key)
            except Exception:
                self.root.configure(bg=self.theme.capsule_bg)
        else:
            self.root.configure(bg=self.theme.capsule_bg)

    def _place_capsule(self) -> None:
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = int(self.cfg.get("win_x", -1))
        y = int(self.cfg.get("win_y", -1))
        if x < 0 or y < 0 or x > sw - 60 or y > sh - 40:
            x = (sw - CAPSULE_W) // 2
            y = sh - CAPSULE_H - 96
        self.root.geometry(f"{CAPSULE_W}x{CAPSULE_H}+{x}+{y}")

    def _background_init(self) -> None:
        # 1. Hotkey & SafeTyper
        try:
            import keyboard

            self.keyboard = keyboard
            self.typer = SafeTyper(keyboard_mod=keyboard)
            self._register_hotkeys()
        except Exception as e:
            self.ui_queue.put(("status", f"熱鍵模組異常: {e}"))

        # 2. Input devices
        self._mic_devices = _list_input_devices()

        # 3. System tray
        self._setup_tray()

        # 4. Preload Silero VAD silently (ONNX, ~40ms)
        if self.cfg.get("use_silero_vad", True):
            vad = SileroStreamVAD()
            if vad.available:
                self.vad = vad

        # 5. If user explicitly chose local Whisper engine, preload in background
        if self.cfg.get("engine") == "whisper":
            self.engines.preload_whisper_async(
                self.cfg,
                on_status=lambda msg: self.ui_queue.put(("status", msg)),
            )

    def _build_context_menu(self) -> None:
        menu = tk.Menu(self.root, tearoff=0)
        theme_menu = tk.Menu(menu, tearoff=0)
        for tid, label in theme_choices():
            theme_menu.add_command(label=label, command=lambda t=tid: self.set_theme(t))
        viz_menu = tk.Menu(menu, tearoff=0)
        for vid, label in VISUALIZERS:
            viz_menu.add_command(label=label, command=lambda v=vid: self.set_visualizer(v))

        menu.add_command(label="開始 / 停止錄音", command=self.toggle_recording)
        self.phrases_menu = tk.Menu(menu, tearoff=0)
        menu.add_cascade(label="常用句", menu=self.phrases_menu)
        self._rebuild_phrases_menu()
        menu.add_separator()
        menu.add_cascade(label="介面主題 (A–F)", menu=theme_menu)
        menu.add_cascade(label="音譜風格 (01–05)", menu=viz_menu)
        menu.add_separator()
        menu.add_command(label="設定面板", command=lambda: self.open_settings("engine"))
        menu.add_command(label="歷史紀錄", command=lambda: self.open_settings("history"))
        menu.add_command(label="最小化至系統匣", command=self.hide_capsule)
        menu.add_separator()
        menu.add_command(label="結束程式", command=self.quit)
        self.ctx_menu = menu

    def _bind_capsule_events(self) -> None:
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Button-3>", self._on_right_click)
        self.canvas.bind("<Double-Button-1>", lambda _e: self.open_settings("engine"))

    def _hit_button(self, x: int, y: int) -> Optional[str]:
        # Compact icon buttons along right edge inside capsule
        if 12 <= y <= 40:
            if CAPSULE_W - 38 <= x <= CAPSULE_W - 14:
                return "hide"
            if CAPSULE_W - 64 <= x <= CAPSULE_W - 40:
                return "settings"
            if CAPSULE_W - 90 <= x <= CAPSULE_W - 66:
                return "viz"
            if CAPSULE_W - 116 <= x <= CAPSULE_W - 92:
                return "theme"
        # Left mic orb area click toggles recording
        if x <= 62 and 10 <= y <= CAPSULE_H - 10:
            return "mic"
        return None

    def _on_press(self, event) -> None:
        self._drag_origin = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())
        self._drag_moved = False
        self._pressed_btn = self._hit_button(event.x, event.y)

    def _on_drag(self, event) -> None:
        nx = event.x_root - self._drag_origin[0]
        ny = event.y_root - self._drag_origin[1]
        if abs(nx - self.root.winfo_x()) > 3 or abs(ny - self.root.winfo_y()) > 3:
            self._drag_moved = True
        self.root.geometry(f"+{nx}+{ny}")

    def _on_release(self, _event) -> None:
        if self._drag_moved:
            self.cfg["win_x"] = self.root.winfo_x()
            self.cfg["win_y"] = self.root.winfo_y()
            self._schedule_save_config()
            return
        btn = getattr(self, "_pressed_btn", None)
        if btn == "settings":
            self.open_settings("engine")
        elif btn == "theme":
            self.cycle_theme()
        elif btn == "viz":
            self.cycle_visualizer()
        elif btn == "hide":
            self.hide_capsule()
        elif btn == "mic":
            self.toggle_recording()

    def _rebuild_phrases_menu(self) -> None:
        if not hasattr(self, "phrases_menu"):
            return
        self.phrases_menu.delete(0, "end")
        phrases = [p.strip() for p in (self.cfg.get("quick_phrases") or []) if p and p.strip()]
        if not phrases:
            self.phrases_menu.add_command(label="（尚未設定常用句）", state="disabled")
            return
        for phrase in phrases:
            lbl = phrase if len(phrase) <= 22 else phrase[:21] + "…"
            self.phrases_menu.add_command(
                label=lbl,
                command=lambda p=phrase: self.root.after(120, lambda txt=p: self.paste_quick_phrase(txt)),
            )

    def paste_quick_phrase(self, phrase: str) -> None:
        if not phrase:
            return
        if self.typer is not None:
            self.typer.type_text(
                phrase,
                auto_enter_mode="none",
                use_sendinput=bool(self.cfg.get("use_sendinput", True)),
                sendinput_max_len=int(self.cfg.get("sendinput_max_len", 120)),
            )
            self._flash_status(f"已貼上常用句：{phrase[:16]}")
        else:
            self.root.clipboard_clear()
            self.root.clipboard_append(phrase)
            self._flash_status("已複製常用句至剪貼簿")

    def _on_right_click(self, event) -> None:
        try:
            self.ctx_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.ctx_menu.grab_release()

    # ── Theme & Visualizer switching (live + persisted) ──────
    def set_theme(self, theme_id: str) -> None:
        if theme_id not in THEMES:
            return
        self.cfg["theme"] = theme_id
        self.theme = get_theme(theme_id)
        save_config(self.cfg)
        self._apply_transparent_key()
        self.canvas.configure(bg=self.theme.transparent_key)
        self._render_capsule()
        if self.settings_win is not None and self.settings_win.winfo_exists():
            self.settings_win.apply_theme(self.theme)

    def cycle_theme(self) -> None:
        cur = self.cfg.get("theme", "cyber_dark")
        idx = THEME_ORDER.index(cur) if cur in THEME_ORDER else 0
        nxt = THEME_ORDER[(idx + 1) % len(THEME_ORDER)]
        self.set_theme(nxt)
        self._flash_status(f"主題：{THEMES[nxt].name}")

    def set_visualizer(self, viz_id: str) -> None:
        ids = [v[0] for v in VISUALIZERS]
        if viz_id not in ids:
            return
        self.cfg["visualizer"] = viz_id
        save_config(self.cfg)
        self._render_capsule()
        if self.settings_win is not None and self.settings_win.winfo_exists():
            self.settings_win.sync_viz_selection(viz_id)

    def cycle_visualizer(self) -> None:
        ids = [v[0] for v in VISUALIZERS]
        cur = self.cfg.get("visualizer", "siri_halo")
        idx = ids.index(cur) if cur in ids else 0
        nxt = ids[(idx + 1) % len(ids)]
        label = dict(VISUALIZERS)[nxt]
        self.set_visualizer(nxt)
        self._flash_status(f"音譜：{label}")

    def _flash_status(self, msg: str) -> None:
        self._status_text = msg
        self._render_capsule()

    def _schedule_save_config(self) -> None:
        if self._win_pos_timer:
            try:
                self.root.after_cancel(self._win_pos_timer)
            except Exception:
                pass
        self._win_pos_timer = self.root.after(250, lambda: save_config(self.cfg))

    def update_config(self, updates: Dict[str, Any], rebind_hotkeys: bool = False) -> None:
        self.cfg.update(updates)
        save_config(self.cfg)
        if "theme" in updates:
            self.set_theme(self.cfg["theme"])
        if "visualizer" in updates:
            self.set_visualizer(self.cfg["visualizer"])
        if "opacity" in updates:
            try:
                self.root.attributes("-alpha", max(0.45, min(1.0, float(self.cfg["opacity"]))))
            except Exception:
                pass
        if "quick_phrases" in updates:
            self._rebuild_phrases_menu()
        if rebind_hotkeys:
            self._register_hotkeys()
        if self._state == "idle":
            hk = self.cfg.get("hotkey", "f9").upper()
            mode = "長按" if self.cfg.get("record_mode") == "push_to_talk" else "按一下"
            self._status_text = f"{mode} {hk} 開始語音輸入"
        self._render_capsule()

    # ── Hotkeys ──────────────────────────────────────────────
    def _clear_hotkeys(self) -> None:
        if self.keyboard is None:
            return
        for h in self._hotkey_handles:
            try:
                self.keyboard.remove_hotkey(h)
            except Exception:
                pass
        self._hotkey_handles.clear()
        for h in self._hook_handles:
            try:
                self.keyboard.unhook(h)
            except Exception:
                pass
        self._hook_handles.clear()

    def _register_hotkeys(self) -> None:
        if self.keyboard is None:
            return
        self._clear_hotkeys()
        hk = (self.cfg.get("hotkey") or "f9").strip().lower()
        mode = self.cfg.get("record_mode", "toggle")

        try:
            if mode == "push_to_talk" and "+" not in hk:
                self._hook_handles.append(
                    self.keyboard.on_press_key(hk, self._on_ptt_down, suppress=False)
                )
                self._hook_handles.append(
                    self.keyboard.on_release_key(hk, self._on_ptt_up, suppress=False)
                )
            else:
                self._hotkey_handles.append(
                    self.keyboard.add_hotkey(hk, lambda: self.ui_queue.put(("toggle", None)))
                )
        except Exception as e:
            self.ui_queue.put(("status", f"無法註冊熱鍵 {hk}: {e}"))

        rep = (self.cfg.get("hotkey_repeat") or "").strip().lower()
        if rep and rep != "none":
            try:
                self._hotkey_handles.append(
                    self.keyboard.add_hotkey(rep, lambda: self.ui_queue.put(("repeat", None)))
                )
            except Exception:
                pass

        hist = (self.cfg.get("hotkey_history") or "").strip().lower()
        if hist and hist != "none":
            try:
                self._hotkey_handles.append(
                    self.keyboard.add_hotkey(hist, lambda: self.ui_queue.put(("open_history", None)))
                )
            except Exception:
                pass

    def _on_ptt_down(self, _event) -> None:
        if not self._ptt_active and not self._recording_flag.is_set():
            self._ptt_active = True
            self.ui_queue.put(("start", None))

    def _on_ptt_up(self, _event) -> None:
        if self._ptt_active:
            self._ptt_active = False
            self.ui_queue.put(("stop", None))

    # ── Recording & Transcription ────────────────────────────
    def toggle_recording(self) -> None:
        if self._recording_flag.is_set():
            self.stop_recording()
        else:
            self.start_recording()

    def start_recording(self) -> None:
        if self._state == "transcribing" or self._recording_flag.is_set():
            return
        if self.cfg.get("engine") == "winh":
            self._trigger_winh()
            return

        self.root.deiconify()
        self._recording_flag.set()
        self._stop_requested.clear()
        self._state = "recording"
        self._partial_text = ""
        self._last_partial_ts = time.monotonic()
        hk = self.cfg.get("hotkey", "f9").upper()
        self._status_text = f"聆聽中... ({hk} 結束)"
        with self._audio_lock:
            self._frames = []
        if self.vad is not None:
            self.vad.reset()
        threading.Thread(target=self._record_worker, daemon=True).start()

    def stop_recording(self) -> None:
        if not self._recording_flag.is_set():
            return
        self._stop_requested.set()

    def _trigger_winh(self) -> None:
        if self.keyboard is not None:
            try:
                self.keyboard.send("win+h")
                self._flash_status("已呼叫 Windows 內建聽寫 (Win+H)")
            except Exception as e:
                self._flash_status(f"Win+H 失敗: {e}")

    def _vad_silence_limit_sec(self) -> Optional[float]:
        mode = self.cfg.get("vad_mode", "1.5s")
        if mode == "1.0s":
            return 1.0
        if mode == "1.5s":
            return 1.5
        if mode == "2.0s":
            return 2.0
        return None

    def _record_worker(self) -> None:
        import pyaudio

        pa = pyaudio.PyAudio()
        mic_idx = int(self.cfg.get("mic_index", -1))
        kwargs: Dict[str, Any] = {
            "format": pyaudio.paInt16,
            "channels": 1,
            "rate": SAMPLE_RATE,
            "input": True,
            "frames_per_buffer": CHUNK_SAMPLES,
        }
        if mic_idx >= 0:
            kwargs["input_device_index"] = mic_idx

        stream = None
        silence_limit = self._vad_silence_limit_sec()
        use_silero = bool(self.cfg.get("use_silero_vad", True)) and self.vad is not None and self.vad.available
        has_spoken = False
        silence_started: Optional[float] = None
        sens = float(self.cfg.get("sensitivity", 1.4))
        t_start = time.monotonic()

        try:
            stream = pa.open(**kwargs)
            while not self._stop_requested.is_set() and not self._shutdown_flag.is_set():
                try:
                    chunk = stream.read(CHUNK_SAMPLES, exception_on_overflow=False)
                except Exception:
                    break
                with self._audio_lock:
                    self._frames.append(chunk)

                vol = _compute_rms_norm(chunk, sensitivity=sens)
                self._target_volume = vol

                # Silero VAD / RMS energy check for auto-stop
                is_speech = False
                if use_silero and self.vad is not None:
                    prob = self.vad.speech_prob(chunk)
                    if prob is not None:
                        is_speech = prob >= 0.45
                    else:
                        is_speech = vol >= 0.14
                else:
                    is_speech = vol >= 0.14

                now = time.monotonic()
                if is_speech:
                    has_spoken = True
                    silence_started = None
                elif has_spoken and silence_limit is not None:
                    if silence_started is None:
                        silence_started = now
                    elif now - silence_started >= silence_limit:
                        break

                # Max safety duration: 60s
                if now - t_start >= 60.0:
                    break

                # Phase 2 experimental streaming partial preview (CAPSULE ONLY, never typed!)
                if self.cfg.get("enable_partial_preview", False):
                    interval = max(0.7, float(self.cfg.get("partial_interval_sec", 1.0)))
                    if has_spoken and not self._partial_busy.is_set() and (now - self._last_partial_ts) >= interval:
                        self._last_partial_ts = now
                        with self._audio_lock:
                            snap = b"".join(self._frames)
                        if len(snap) >= SAMPLE_RATE * 2 * 0.6:
                            self._partial_busy.set()
                            threading.Thread(target=self._partial_preview_worker, args=(snap,), daemon=True).start()
        except Exception as e:
            self.ui_queue.put(("status", f"麥克風錯誤: {e}"))
        finally:
            if stream is not None:
                try:
                    stream.stop_stream()
                    stream.close()
                except Exception:
                    pass
            try:
                pa.terminate()
            except Exception:
                pass
            self._recording_flag.clear()
            self._target_volume = 0.0

        with self._audio_lock:
            pcm = b"".join(self._frames)
            self._frames = []

        if self._shutdown_flag.is_set():
            return
        if len(pcm) < SAMPLE_RATE * 2 * 0.25:
            self.ui_queue.put(("idle", "錄音過短，已略過"))
            return

        self.ui_queue.put(("transcribing", "辨識中..."))
        res = self.engines.transcribe(
            pcm,
            self.cfg,
            on_status=lambda msg: self.ui_queue.put(("status", msg)),
        )
        self._last_latency_ms = res.latency_ms
        self._last_engine_label = (
            "Whisper(備援)" if res.fallback_used and res.engine_used == "whisper"
            else ("Google" if res.engine_used == "google" else (f"Whisper" if res.engine_used == "whisper" else "-"))
        )

        if res.error:
            self.ui_queue.put(("idle", f"錯誤: {res.error[:26]}"))
            return
        if res.no_speech or not res.text.strip():
            self.ui_queue.put(("idle", "未偵測到語音"))
            return

        raw_text = res.text.strip()
        if self.cfg.get("enable_voice_commands", False):
            cmd = detect_voice_command(raw_text)
            if cmd and self.keyboard is not None:
                if cmd == "clear":
                    self.keyboard.send("ctrl+a")
                    self.keyboard.send("backspace")
                elif cmd == "select_all":
                    self.keyboard.send("ctrl+a")
                elif cmd == "paste":
                    self.keyboard.send("ctrl+v")
                elif cmd == "enter":
                    self.keyboard.send("enter")
                self.ui_queue.put(("idle", f"執行指令: {raw_text}"))
                return

        final_text = process_text(raw_text, self.cfg)
        self._last_text = final_text
        append_log(f"[{self._last_engine_label} {res.latency_ms}ms] {final_text}", bool(self.cfg.get("save_log", True)))

        if self.typer is not None:
            method = self.typer.type_text(
                final_text,
                auto_enter_mode=self.cfg.get("auto_enter_mode", "none"),
                use_sendinput=bool(self.cfg.get("use_sendinput", True)),
                sendinput_max_len=int(self.cfg.get("sendinput_max_len", 120)),
            )
            tag = "SendInput" if method == "sendinput" else "剪貼簿"
        else:
            tag = "完成"

        preview = final_text.replace("\n", " ")
        if len(preview) > 22:
            preview = preview[:22] + "…"
        self.ui_queue.put(("done", f"✓ {preview} ({tag})"))

    def _partial_preview_worker(self, pcm_snapshot: bytes) -> None:
        """Experimental: show live partial preview inside capsule ONLY (never types into target window)."""
        try:
            if not self._recording_flag.is_set():
                return
            # Prefer local Whisper if already warm in memory (zero network traffic)
            if self.engines.whisper.is_ready:
                txt = self.engines.whisper.transcribe(
                    pcm_snapshot,
                    model_size=self.cfg.get("model_size", "small"),
                    cpu_threads=int(self.cfg.get("cpu_threads", 8)),
                    language=self.cfg.get("language", "zh"),
                    use_vad_filter=False,
                    beam_size=1,
                )
            elif self.cfg.get("engine", "auto") in ("auto", "google"):
                from .engines import transcribe_google_web

                # Keep partial request snappy (1.5s cap)
                txt = transcribe_google_web(pcm_snapshot, language=self.cfg.get("language", "zh"), timeout=1.5)
            else:
                return
            if txt and self._recording_flag.is_set():
                self.ui_queue.put(("partial", txt.strip()))
        except Exception:
            pass
        finally:
            self._partial_busy.clear()

    def repeat_last(self) -> None:
        if not self._last_text or self.typer is None:
            self._flash_status("尚無可重複貼上的內容")
            return
        self.typer.type_text(
            self._last_text,
            auto_enter_mode=self.cfg.get("auto_enter_mode", "none"),
            use_sendinput=bool(self.cfg.get("use_sendinput", True)),
            sendinput_max_len=int(self.cfg.get("sendinput_max_len", 120)),
        )
        self._flash_status("已重複輸入上次文字")

    # ── UI Queue & Animation Loop ────────────────────────────
    def _poll_ui_queue(self) -> None:
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "toggle":
                    self.toggle_recording()
                elif kind == "start":
                    self.start_recording()
                elif kind == "stop":
                    self.stop_recording()
                elif kind == "repeat":
                    self.repeat_last()
                elif kind == "open_history":
                    self.open_settings("history")
                elif kind == "open_settings":
                    self.open_settings("engine")
                elif kind == "show":
                    self.show_capsule()
                elif kind == "quit":
                    self.quit()
                    return
                elif kind == "partial":
                    self._partial_text = str(payload)
                elif kind == "status":
                    self._status_text = str(payload)
                elif kind == "transcribing":
                    self._state = "transcribing"
                    self._status_text = str(payload)
                elif kind == "mic_test_result":
                    if self.settings_win is not None and self.settings_win.winfo_exists():
                        self.settings_win.set_mic_status(str(payload))
                elif kind == "model_status":
                    if self.settings_win is not None and self.settings_win.winfo_exists():
                        self.settings_win.set_model_status(str(payload))
                elif kind in ("idle", "done"):
                    self._state = "idle"
                    self._partial_text = ""
                    self._status_text = str(payload)
                    if kind == "done" and self.settings_win is not None and self.settings_win.winfo_exists():
                        self.settings_win.refresh_history()
        except queue.Empty:
            pass
        if not self._shutdown_flag.is_set():
            self.root.after(24, self._poll_ui_queue)

    def _animate_loop(self) -> None:
        if self._shutdown_flag.is_set():
            return
        active = self._state in ("recording", "testing", "transcribing")
        if not self.root.winfo_viewable():
            # Hidden in tray: skip redraw completely to keep CPU near 0%
            self.root.after(250, self._animate_loop)
            return
        self._phase += 0.14 if self._state in ("recording", "testing") else (0.18 if self._state == "transcribing" else 0.08)
        self._volume += (self._target_volume - self._volume) * 0.35
        self._render_capsule()
        # 30 fps while active, 8 fps when idle to save CPU
        self.root.after(33 if active else 125, self._animate_loop)

    def _render_capsule(self) -> None:
        c = self.canvas
        t = self.theme
        c.delete("all")

        pad = 3
        r = t.corner_radius
        border_col = t.danger if self._state == "recording" else (t.warning if self._state == "transcribing" else t.capsule_border)
        glow_col = blend_hex(t.capsule_bg, border_col, 0.38 if self._state == "recording" else 0.22)

        # Outer subtle halo border + main rounded capsule body
        _draw_rounded_rect(c, pad - 1, pad - 1, CAPSULE_W - pad + 1, CAPSULE_H - pad + 1, r + 1, fill="", outline=glow_col, width=2)
        _draw_rounded_rect(c, pad, pad, CAPSULE_W - pad, CAPSULE_H - pad, r, fill=t.capsule_bg, outline=border_col, width=1.6)

        # Full-bleed glowing audio visualizer filling capsule interior
        viz_style = self.cfg.get("visualizer", "siri_halo")
        self.viz.render(
            c,
            viz_style,
            t,
            self._phase,
            self._volume,
            self._state,
            width=CAPSULE_W - 24,
            height=CAPSULE_H - 18,
            x0=12,
            y0=9,
        )

        # Subtle top/bottom translucent scrim for crisp readability over glowing spectrum
        hk = (self.cfg.get("hotkey") or "f9").upper()
        badge_txt = _engine_badge_text(self.cfg, self._last_engine_label)
        if t.show_latency and self._last_latency_ms > 0:
            badge_txt = f"{badge_txt} · {self._last_latency_ms}ms"

        # Left mic indicator dot
        dot_col = t.danger if self._state == "recording" else (t.warning if self._state == "transcribing" else t.accent)
        c.create_oval(16, 15, 24, 23, fill=dot_col, outline="")
        c.create_text(
            30, 19, anchor="w", text=hk,
            fill=t.capsule_badge_fg, font=("Segoe UI", 8, "bold"),
        )
        # Engine pill badge
        c.create_text(
            64, 19, anchor="w", text=badge_txt,
            fill=blend_hex(t.capsule_bg, t.capsule_text, 0.72), font=("Segoe UI", 8),
        )

        # Compact right action glyphs (Theme, Viz, Settings, Hide)
        icon_col = blend_hex(t.capsule_bg, t.capsule_text, 0.78)
        c.create_text(CAPSULE_W - 104, 19, text="◐", fill=icon_col, font=("Segoe UI Symbol", 10))
        c.create_text(CAPSULE_W - 78, 19, text="∿", fill=icon_col, font=("Segoe UI Symbol", 11))
        c.create_text(CAPSULE_W - 52, 19, text="⚙", fill=icon_col, font=("Segoe UI Symbol", 10))
        c.create_text(CAPSULE_W - 26, 19, text="—", fill=icon_col, font=("Segoe UI", 9, "bold"))

        # Partial preview (capsule-only experimental) OR status hint at bottom
        if self._partial_text and self._state == "recording":
            txt = f"預覽：{self._partial_text}"
            if len(txt) > 34:
                txt = "…" + txt[-33:]
            txt_col = t.accent_alt if t.is_dark else t.accent
        else:
            txt = self._status_text
            if len(txt) > 36:
                txt = txt[:35] + "…"
            txt_col = t.capsule_text

        # Text shadow for legibility over bright glow waves
        if t.is_dark:
            c.create_text(CAPSULE_W / 2 + 1, CAPSULE_H - 16 + 1, text=txt, fill="#000000", font=("Microsoft JhengHei UI", 9))
        c.create_text(CAPSULE_W / 2, CAPSULE_H - 16, text=txt, fill=txt_col, font=("Microsoft JhengHei UI", 9))

    # ── Settings Window & Tray ───────────────────────────────
    def open_settings(self, tab: str = "engine") -> None:
        if self.settings_win is not None and self.settings_win.winfo_exists():
            self.settings_win.deiconify()
            self.settings_win.lift()
            self.settings_win.select_tab(tab)
            return
        self.settings_win = SettingsWindow(self, initial_tab=tab)

    def show_capsule(self) -> None:
        self.root.deiconify()
        self.root.lift()

    def hide_capsule(self) -> None:
        if self.cfg.get("minimize_to_tray", True) and self.tray_icon is not None:
            self.root.withdraw()
        else:
            self.root.iconify()

    def _setup_tray(self) -> None:
        try:
            import pystray
            from PIL import Image, ImageDraw

            img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.ellipse((6, 6, 58, 58), fill=(10, 132, 255, 255))
            d.rounded_rectangle((24, 16, 40, 38), radius=8, fill=(255, 255, 255, 255))
            d.arc((18, 24, 46, 46), start=0, end=180, fill=(255, 255, 255, 255), width=3)
            d.line((32, 46, 32, 52), fill=(255, 255, 255, 255), width=3)

            menu = pystray.Menu(
                pystray.MenuItem("顯示懸浮膠囊", lambda: self.ui_queue.put(("show", None)), default=True),
                pystray.MenuItem("開始/停止錄音", lambda: self.ui_queue.put(("toggle", None))),
                pystray.MenuItem("設定面板", lambda: self.ui_queue.put(("open_settings", None))),
                pystray.MenuItem("歷史紀錄", lambda: self.ui_queue.put(("open_history", None))),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("結束程式", lambda: self.ui_queue.put(("quit", None))),
            )
            icon = pystray.Icon("VoiceInput", img, "VoiceInput 語音輸入", menu)
            self.tray_icon = icon
            threading.Thread(target=icon.run, daemon=True).start()
        except Exception:
            self.tray_icon = None

    def test_microphone(self) -> None:
        def _worker():
            try:
                import pyaudio

                pa = pyaudio.PyAudio()
                mic_idx = int(self.cfg.get("mic_index", -1))
                kw: Dict[str, Any] = {
                    "format": pyaudio.paInt16,
                    "channels": 1,
                    "rate": SAMPLE_RATE,
                    "input": True,
                    "frames_per_buffer": CHUNK_SAMPLES,
                }
                if mic_idx >= 0:
                    kw["input_device_index"] = mic_idx
                self._state = "testing"
                stream = pa.open(**kw)
                peak = 0.0
                t0 = time.monotonic()
                while time.monotonic() - t0 < 2.0 and not self._shutdown_flag.is_set():
                    chunk = stream.read(CHUNK_SAMPLES, exception_on_overflow=False)
                    v = _compute_rms_norm(chunk, float(self.cfg.get("sensitivity", 1.4)))
                    self._target_volume = v
                    peak = max(peak, v)
                stream.stop_stream()
                stream.close()
                pa.terminate()
                self._target_volume = 0.0
                self._state = "idle"
                msg = f"麥克風正常，峰值音量 {int(peak * 100)}%" if peak > 0.06 else f"音量偏低 ({int(peak * 100)}%)，請確認麥克風"
                self.ui_queue.put(("mic_test_result", msg))
            except Exception as e:
                self._state = "idle"
                self._target_volume = 0.0
                self.ui_queue.put(("mic_test_result", f"麥克風測試失敗：{e}"))

        threading.Thread(target=_worker, daemon=True).start()

    def quit(self) -> None:
        self._shutdown_flag.set()
        self._stop_requested.set()
        self._clear_hotkeys()
        save_config(self.cfg)
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def run(self) -> None:
        self.root.mainloop()


class SettingsWindow(tk.Toplevel):
    """Compact Traditional Chinese settings window with left sidebar navigation."""

    NAV_ITEMS = [
        ("engine", "辨識引擎"),
        ("polish", "AI潤飾"),
        ("hotkey", "快捷鍵"),
        ("dict", "詞彙字典"),
        ("history", "歷史紀錄"),
    ]

    def __init__(self, app: VoiceInputApp, initial_tab: str = "engine"):
        super().__init__(app.root)
        self.app = app
        self.theme: Theme = app.theme
        self.current_tab = initial_tab
        self.title("VoiceInput 設定")
        self.geometry("760x540")
        self.minsize(700, 480)
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        self._nav_buttons: Dict[str, tk.Button] = {}
        self._theme_buttons: Dict[str, tk.Button] = {}
        self._viz_buttons: Dict[str, tk.Button] = {}
        self._vars: Dict[str, Any] = {}
        self._pages: Dict[str, tk.Frame] = {}

        self._build_layout()
        self.apply_theme(self.theme)
        self.select_tab(initial_tab)

    def _build_layout(self) -> None:
        self.sidebar = tk.Frame(self, width=152)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        self.brand_lbl = tk.Label(self.sidebar, text="VoiceInput", font=("Segoe UI", 12, "bold"), anchor="w")
        self.brand_lbl.pack(fill="x", padx=16, pady=(16, 2))
        self.ver_lbl = tk.Label(self.sidebar, text="v2.0 合併版", font=("Microsoft JhengHei UI", 8), anchor="w")
        self.ver_lbl.pack(fill="x", padx=16, pady=(0, 12))

        for key, title in self.NAV_ITEMS:
            btn = tk.Button(
                self.sidebar,
                text=f"  {title}",
                anchor="w",
                relief="flat",
                bd=0,
                cursor="hand2",
                font=("Microsoft JhengHei UI", 9, "bold"),
                padx=12,
                pady=8,
                command=lambda k=key: self.select_tab(k),
            )
            btn.pack(fill="x", padx=8, pady=2)
            self._nav_buttons[key] = btn

        # Bottom quick info
        self.side_hint = tk.Label(
            self.sidebar,
            text=f"設定自動記憶\n{CONFIG_PATH.name}",
            font=("Microsoft JhengHei UI", 7),
            justify="left",
            anchor="sw",
        )
        self.side_hint.pack(side="bottom", fill="x", padx=14, pady=12)

        self.content = tk.Frame(self)
        self.content.pack(side="left", fill="both", expand=True)

        self._build_engine_page()
        self._build_polish_page()
        self._build_hotkey_page()
        self._build_dict_page()
        self._build_history_page()

    def select_tab(self, tab: str) -> None:
        if tab not in self._pages:
            tab = "engine"
        self.current_tab = tab
        for k, frame in self._pages.items():
            if k == tab:
                frame.pack(fill="both", expand=True, padx=18, pady=14)
            else:
                frame.pack_forget()
        if tab == "history":
            self.refresh_history()
        self._restyle_nav()

    def _card(self, parent, title: str) -> tk.Frame:
        wrap = tk.Frame(parent, bd=1, relief="solid")
        wrap.pack(fill="x", pady=(0, 10))
        lbl = tk.Label(wrap, text=title, font=("Microsoft JhengHei UI", 9, "bold"), anchor="w")
        lbl.pack(fill="x", padx=12, pady=(8, 4))
        body = tk.Frame(wrap)
        body.pack(fill="x", padx=12, pady=(0, 10))
        wrap._card_title = lbl  # type: ignore[attr-defined]
        wrap._card_body = body  # type: ignore[attr-defined]
        return body

    # ── Page 1: 辨識引擎 ─────────────────────────────────────
    def _build_engine_page(self) -> None:
        page = tk.Frame(self.content)
        self._pages["engine"] = page
        cfg = self.app.cfg

        c1 = self._card(page, "辨識引擎與備援鏈")
        self._vars["engine"] = tk.StringVar(value=cfg.get("engine", "auto"))
        eng_map = dict(ENGINE_LABELS)
        self._vars["engine_disp"] = tk.StringVar(value=eng_map.get(cfg.get("engine", "auto"), ENGINE_LABELS[0][1]))
        cb_eng = ttk.Combobox(c1, textvariable=self._vars["engine_disp"], values=[lbl for _, lbl in ENGINE_LABELS], state="readonly", width=38)
        cb_eng.pack(anchor="w", pady=(0, 6))
        cb_eng.bind("<<ComboboxSelected>>", lambda _e: self._on_engine_change())

        row = tk.Frame(c1)
        row.pack(fill="x", pady=2)
        tk.Label(row, text="本機模型：", font=("Microsoft JhengHei UI", 9)).pack(side="left")
        self._vars["model_size"] = tk.StringVar(value=cfg.get("model_size", "small"))
        cb_model = ttk.Combobox(row, textvariable=self._vars["model_size"], values=MODEL_CHOICES, state="readonly", width=15)
        cb_model.pack(side="left", padx=(4, 14))
        cb_model.bind("<<ComboboxSelected>>", lambda _e: self.app.update_config({"model_size": self._vars["model_size"].get()}))

        tk.Label(row, text="CPU 執行緒：", font=("Microsoft JhengHei UI", 9)).pack(side="left")
        self._vars["cpu_threads"] = tk.StringVar(value=str(int(cfg.get("cpu_threads", 8))))
        sp = tk.Spinbox(row, from_=1, to=32, width=5, textvariable=self._vars["cpu_threads"], command=self._on_threads_change)
        sp.pack(side="left", padx=4)
        sp.bind("<FocusOut>", lambda _e: self._on_threads_change())
        sp.bind("<Return>", lambda _e: self._on_threads_change())

        row2 = tk.Frame(c1)
        row2.pack(fill="x", pady=(6, 0))
        self._vars["enable_fallback"] = tk.BooleanVar(value=bool(cfg.get("enable_fallback", True)))
        tk.Checkbutton(row2, text="Google 3s 超時/無語音自動降級本機 Whisper", variable=self._vars["enable_fallback"], command=lambda: self.app.update_config({"enable_fallback": self._vars["enable_fallback"].get()})).pack(side="left")

        self._vars["google_timeout"] = tk.StringVar(value=str(float(cfg.get("google_timeout", 3.0))))
        tk.Label(row2, text="  超時(秒)：").pack(side="left")
        sp_to = tk.Spinbox(row2, from_=1.0, to=10.0, increment=0.5, width=5, textvariable=self._vars["google_timeout"], command=self._on_timeout_change)
        sp_to.pack(side="left")
        sp_to.bind("<FocusOut>", lambda _e: self._on_timeout_change())
        sp_to.bind("<Return>", lambda _e: self._on_timeout_change())

        c2 = self._card(page, "麥克風與 VAD 語音偵測")
        mic_row = tk.Frame(c2)
        mic_row.pack(fill="x", pady=2)
        tk.Label(mic_row, text="麥克風：").pack(side="left")
        mic_labels = [lbl for _, lbl in self.app._mic_devices]
        cur_idx = int(cfg.get("mic_index", -1))
        cur_lbl = next((lbl for i, lbl in self.app._mic_devices if i == cur_idx), mic_labels[0])
        self._vars["mic_disp"] = tk.StringVar(value=cur_lbl)
        cb_mic = ttk.Combobox(mic_row, textvariable=self._vars["mic_disp"], values=mic_labels, state="readonly", width=36)
        cb_mic.pack(side="left", padx=4)
        cb_mic.bind("<<ComboboxSelected>>", lambda _e: self._on_mic_change())
        tk.Button(mic_row, text="測試麥克風", command=self._on_test_mic, relief="groove", padx=8).pack(side="left", padx=6)

        self._mic_status = tk.Label(c2, text="", font=("Microsoft JhengHei UI", 8), anchor="w")
        self._mic_status.pack(fill="x", pady=(2, 4))

        vad_row = tk.Frame(c2)
        vad_row.pack(fill="x")
        self._vars["use_silero_vad"] = tk.BooleanVar(value=bool(cfg.get("use_silero_vad", True)))
        tk.Checkbutton(vad_row, text="啟用 Silero VAD", variable=self._vars["use_silero_vad"], command=lambda: self.app.update_config({"use_silero_vad": self._vars["use_silero_vad"].get()})).pack(side="left")
        tk.Label(vad_row, text="  靜音停止：").pack(side="left")
        self._vars["vad_mode"] = tk.StringVar(value=cfg.get("vad_mode", "1.5s"))
        cb_vad = ttk.Combobox(vad_row, textvariable=self._vars["vad_mode"], values=VAD_MODES, state="readonly", width=8)
        cb_vad.pack(side="left")
        cb_vad.bind("<<ComboboxSelected>>", lambda _e: self.app.update_config({"vad_mode": self._vars["vad_mode"].get()}))

        c3 = self._card(page, "實驗功能與外置模型")
        self._vars["enable_partial_preview"] = tk.BooleanVar(value=bool(cfg.get("enable_partial_preview", False)))
        tk.Checkbutton(
            c3,
            text="啟用串流 partial 即時預覽（只顯示膠囊不打字；未載入本機 Whisper 時每秒送音訊至 Google 雲端）",
            wraplength=460,
            justify="left",
            variable=self._vars["enable_partial_preview"],
            command=lambda: self.app.update_config({"enable_partial_preview": self._vars["enable_partial_preview"].get()}),
        ).pack(anchor="w")

        mdir = tk.Frame(c3)
        mdir.pack(fill="x", pady=(8, 0))
        tk.Label(mdir, text=f"模型目錄：{MODELS_DIR}", font=("Segoe UI", 8)).pack(side="left")
        rt_state = "已就緒（內建或外置）" if has_local_runtime() else f"外置未下載（將自動下載至 {RUNTIME_DIR}）"
        self._model_status_lbl = tk.Label(c3, text=f"狀態：{rt_state}", font=("Microsoft JhengHei UI", 8), anchor="w")
        self._model_status_lbl.pack(fill="x", pady=(4, 4))
        btn_row = tk.Frame(c3)
        btn_row.pack(fill="x")
        tk.Button(btn_row, text="立即預載/下載本機模型", command=self._on_preload_model, relief="groove", padx=10).pack(side="left")
        tk.Button(btn_row, text="開啟模型資料夾", command=lambda: os.startfile(str(MODELS_DIR)) if sys.platform == "win32" else None, relief="groove", padx=10).pack(side="left", padx=8)

    def _on_engine_change(self) -> None:
        disp = self._vars["engine_disp"].get()
        eng_id = next((k for k, v in ENGINE_LABELS if v == disp), "auto")
        self.app.update_config({"engine": eng_id})

    def _on_mic_change(self) -> None:
        disp = self._vars["mic_disp"].get()
        idx = next((i for i, lbl in self.app._mic_devices if lbl == disp), -1)
        self.app.update_config({"mic_index": idx})

    def _on_threads_change(self) -> None:
        val = _safe_int(self._vars["cpu_threads"].get(), 1, 32, int(self.app.cfg.get("cpu_threads", 8)))
        self._vars["cpu_threads"].set(str(val))
        self.app.update_config({"cpu_threads": val})

    def _on_timeout_change(self) -> None:
        val = _safe_float(self._vars["google_timeout"].get(), 1.0, 10.0, float(self.app.cfg.get("google_timeout", 3.0)))
        self._vars["google_timeout"].set(str(val))
        self.app.update_config({"google_timeout": val})

    def set_mic_status(self, msg: str) -> None:
        if hasattr(self, "_mic_status") and self._mic_status.winfo_exists():
            self._mic_status.configure(text=msg)

    def set_model_status(self, msg: str) -> None:
        if hasattr(self, "_model_status_lbl") and self._model_status_lbl.winfo_exists():
            self._model_status_lbl.configure(text=f"狀態：{msg}")

    def _on_test_mic(self) -> None:
        self.set_mic_status("測試中，請對麥克風說話 (2 秒)...")
        self.app.test_microphone()

    def _on_preload_model(self) -> None:
        self.set_model_status("下載/載入中，請稍候...")
        self.app.engines.preload_whisper_async(
            self.app.cfg,
            on_status=lambda m: self.app.ui_queue.put(("model_status", m)),
        )

    # ── Page 2: AI潤飾 ───────────────────────────────────────
    def _build_polish_page(self) -> None:
        page = tk.Frame(self.content)
        self._pages["polish"] = page
        cfg = self.app.cfg

        c1 = self._card(page, "文字潤飾與風格")
        style_map = dict(AI_STYLE_LABELS)
        self._vars["ai_style_disp"] = tk.StringVar(value=style_map.get(cfg.get("ai_style", "smart_polish"), AI_STYLE_LABELS[0][1]))
        cb_st = ttk.Combobox(c1, textvariable=self._vars["ai_style_disp"], values=[lbl for _, lbl in AI_STYLE_LABELS], state="readonly", width=32)
        cb_st.pack(anchor="w", pady=(0, 8))
        cb_st.bind("<<ComboboxSelected>>", lambda _e: self.app.update_config({"ai_style": next((k for k, v in AI_STYLE_LABELS if v == self._vars["ai_style_disp"].get()), "smart_polish")}))

        for key, label in [
            ("auto_punctuation", "自動標點升級（依連接詞與語氣自動補逗號／句號／問號）"),
            ("filter_fillers", "自動過濾贅字（只刪句首：呃、那個、然後、就是）"),
            ("code_switching_polish", "中英混用自動加半形空格"),
            ("clean_cjk_spaces", "自動清除中文單詞間無效空格"),
            ("enable_voice_commands", "啟用語音指令（清除文字 / 全選 / 送出）"),
            ("enable_translation", "啟用即時翻譯（預設翻成英文）"),
        ]:
            var = tk.BooleanVar(value=bool(cfg.get(key, False)))
            self._vars[key] = var
            tk.Checkbutton(c1, text=label, variable=var, command=lambda k=key, v=var: self.app.update_config({k: v.get()})).pack(anchor="w", pady=1)

        c2 = self._card(page, "文字注入方式（SendInput / 剪貼簿還原）")
        self._vars["use_sendinput"] = tk.BooleanVar(value=bool(cfg.get("use_sendinput", True)))
        tk.Checkbutton(
            c2,
            text="優先使用 Win32 SendInput（短句不碰剪貼簿，長句/多行安全還原）",
            variable=self._vars["use_sendinput"],
            command=lambda: self.app.update_config({"use_sendinput": self._vars["use_sendinput"].get()}),
        ).pack(anchor="w", pady=(0, 6))

        erow = tk.Frame(c2)
        erow.pack(fill="x")
        tk.Label(erow, text="輸入後自動送出：").pack(side="left")
        ae_map = dict(AUTO_ENTER_LABELS)
        self._vars["auto_enter_disp"] = tk.StringVar(value=ae_map.get(cfg.get("auto_enter_mode", "none"), AUTO_ENTER_LABELS[0][1]))
        cb_ae = ttk.Combobox(erow, textvariable=self._vars["auto_enter_disp"], values=[lbl for _, lbl in AUTO_ENTER_LABELS], state="readonly", width=16)
        cb_ae.pack(side="left", padx=4)
        cb_ae.bind("<<ComboboxSelected>>", lambda _e: self.app.update_config({"auto_enter_mode": next((k for k, v in AUTO_ENTER_LABELS if v == self._vars["auto_enter_disp"].get()), "none")}))

    # ── Page 3: 快捷鍵（含 6 主題 & 5 音譜即時切換）───────────
    def _build_hotkey_page(self) -> None:
        page = tk.Frame(self.content)
        self._pages["hotkey"] = page
        cfg = self.app.cfg

        c1 = self._card(page, "快捷鍵與錄音模式")
        grid = tk.Frame(c1)
        grid.pack(fill="x")

        tk.Label(grid, text="錄音觸發鍵：").grid(row=0, column=0, sticky="w", pady=3)
        self._vars["hotkey"] = tk.StringVar(value=cfg.get("hotkey", "f9"))
        cb_hk = ttk.Combobox(grid, textvariable=self._vars["hotkey"], values=HOTKEY_CHOICES, state="readonly", width=16)
        cb_hk.grid(row=0, column=1, sticky="w", padx=6)
        cb_hk.bind("<<ComboboxSelected>>", lambda _e: self.app.update_config({"hotkey": self._vars["hotkey"].get().lower()}, rebind_hotkeys=True))

        tk.Label(grid, text="模式：").grid(row=0, column=2, sticky="w", padx=(14, 0))
        self._vars["record_mode"] = tk.StringVar(value=cfg.get("record_mode", "toggle"))
        tk.Radiobutton(grid, text="按一下開關", variable=self._vars["record_mode"], value="toggle", command=lambda: self.app.update_config({"record_mode": "toggle"}, rebind_hotkeys=True)).grid(row=0, column=3, sticky="w")
        tk.Radiobutton(grid, text="長按說話", variable=self._vars["record_mode"], value="push_to_talk", command=lambda: self.app.update_config({"record_mode": "push_to_talk"}, rebind_hotkeys=True)).grid(row=0, column=4, sticky="w")

        tk.Label(grid, text="重複貼上鍵：").grid(row=1, column=0, sticky="w", pady=3)
        self._vars["hotkey_repeat"] = tk.StringVar(value=cfg.get("hotkey_repeat", "f10"))
        cb_rep = ttk.Combobox(grid, textvariable=self._vars["hotkey_repeat"], values=REPEAT_KEY_CHOICES, state="readonly", width=16)
        cb_rep.grid(row=1, column=1, sticky="w", padx=6)
        cb_rep.bind("<<ComboboxSelected>>", lambda _e: self.app.update_config({"hotkey_repeat": self._vars["hotkey_repeat"].get().lower()}, rebind_hotkeys=True))

        tk.Label(grid, text="歷史紀錄鍵：").grid(row=2, column=0, sticky="w", pady=3)
        self._vars["hotkey_history"] = tk.StringVar(value=cfg.get("hotkey_history", "f11"))
        cb_hist = ttk.Combobox(grid, textvariable=self._vars["hotkey_history"], values=HISTORY_KEY_CHOICES, state="readonly", width=16)
        cb_hist.grid(row=2, column=1, sticky="w", padx=6)
        cb_hist.bind("<<ComboboxSelected>>", lambda _e: self.app.update_config({"hotkey_history": self._vars["hotkey_history"].get().lower()}, rebind_hotkeys=True))

        self._vars["minimize_to_tray"] = tk.BooleanVar(value=bool(cfg.get("minimize_to_tray", True)))
        tk.Checkbutton(c1, text="關閉膠囊時最小化至系統匣", variable=self._vars["minimize_to_tray"], command=lambda: self.app.update_config({"minimize_to_tray": self._vars["minimize_to_tray"].get()})).pack(anchor="w", pady=(6, 0))

        # 6 UI Themes A–F
        c2 = self._card(page, "介面主題（6 種，自由切換並自動記憶）")
        tg = tk.Frame(c2)
        tg.pack(fill="x")
        for idx, tid in enumerate(THEME_ORDER):
            th = THEMES[tid]
            r, col = divmod(idx, 3)
            btn = tk.Button(
                tg,
                text=f"● {th.name}",
                relief="solid",
                bd=1,
                padx=8,
                pady=6,
                cursor="hand2",
                font=("Microsoft JhengHei UI", 8, "bold"),
                command=lambda t=tid: self.app.set_theme(t),
            )
            btn.grid(row=r, column=col, sticky="ew", padx=4, pady=4)
            tg.columnconfigure(col, weight=1)
            self._theme_buttons[tid] = btn

        # 5 Audio Visualizers 01–05
        c3 = self._card(page, "音譜視覺化（5 種，放大發光做滿膠囊）")
        vg = tk.Frame(c3)
        vg.pack(fill="x")
        for idx, (vid, vlabel) in enumerate(VISUALIZERS):
            r, col = divmod(idx, 3)
            btn = tk.Button(
                vg,
                text=vlabel,
                relief="solid",
                bd=1,
                padx=8,
                pady=6,
                cursor="hand2",
                font=("Microsoft JhengHei UI", 8, "bold"),
                command=lambda v=vid: self.app.set_visualizer(v),
            )
            btn.grid(row=r, column=col, sticky="ew", padx=4, pady=4)
            vg.columnconfigure(col, weight=1)
            self._viz_buttons[vid] = btn

    def sync_viz_selection(self, viz_id: str) -> None:
        t = self.theme
        for vid, btn in self._viz_buttons.items():
            if vid == viz_id:
                btn.configure(bg=t.accent, fg=t.accent_fg, activebackground=t.accent_hover, activeforeground=t.accent_fg)
            else:
                btn.configure(bg=t.card_alt, fg=t.text, activebackground=t.border, activeforeground=t.text)

    # ── Page 4: 詞彙字典 ─────────────────────────────────────
    def _build_dict_page(self) -> None:
        page = tk.Frame(self.content)
        self._pages["dict"] = page
        cfg = self.app.cfg

        c1 = self._card(page, "繁中 Whisper 風格引導句 (initial_prompt)")
        self._prompt_style = tk.Entry(c1, width=68, font=("Microsoft JhengHei UI", 9))
        self._prompt_style.insert(0, cfg.get("initial_prompt_style", ""))
        self._prompt_style.pack(fill="x", pady=2)

        c2 = self._card(page, "常用熱詞（一行一個，預設含 球球AI同學 / Home Lab / Richart）")
        self._terms_txt = tk.Text(c2, height=6, font=("Microsoft JhengHei UI", 9), wrap="word")
        self._terms_txt.insert("1.0", "\n".join(cfg.get("prompt_terms", [])))
        self._terms_txt.pack(fill="x", pady=2)

        c3 = self._card(page, "自動替換字典（格式：錯字=正確字，一行一條）")
        self._rep_txt = tk.Text(c3, height=4, font=("Microsoft JhengHei UI", 9), wrap="word")
        rep_lines = [f"{k}={v}" for k, v in (cfg.get("replacements") or {}).items()]
        self._rep_txt.insert("1.0", "\n".join(rep_lines))
        self._rep_txt.pack(fill="x", pady=2)

        c4 = self._card(page, "常用句（一行一句，膠囊右鍵選單「常用句」一鍵貼上）")
        self._phrases_txt = tk.Text(c4, height=4, font=("Microsoft JhengHei UI", 9), wrap="word")
        self._phrases_txt.insert("1.0", "\n".join(cfg.get("quick_phrases", [])))
        self._phrases_txt.pack(fill="x", pady=2)

        bar = tk.Frame(page)
        bar.pack(fill="x", pady=(4, 0))
        tk.Button(bar, text="儲存詞彙與字典", command=self._save_dict, relief="groove", padx=14, pady=4).pack(side="left")
        self._dict_saved_lbl = tk.Label(bar, text="", font=("Microsoft JhengHei UI", 8))
        self._dict_saved_lbl.pack(side="left", padx=10)

    def _save_dict(self) -> None:
        style = self._prompt_style.get().strip()
        terms = [ln.strip() for ln in self._terms_txt.get("1.0", "end").splitlines() if ln.strip()]
        phrases = [ln.strip() for ln in self._phrases_txt.get("1.0", "end").splitlines() if ln.strip()]
        reps: Dict[str, str] = {}
        for ln in self._rep_txt.get("1.0", "end").splitlines():
            if "=" in ln:
                k, v = ln.split("=", 1)
                k = k.strip()
                if k:
                    reps[k] = v.strip()
        self.app.update_config({
            "initial_prompt_style": style,
            "prompt_terms": terms,
            "replacements": reps,
            "quick_phrases": phrases,
        })
        self._dict_saved_lbl.configure(text=f"已儲存（熱詞 {len(terms)} / 替換 {len(reps)} / 常用句 {len(phrases)}）")

    # ── Page 5: 歷史紀錄 ─────────────────────────────────────
    def _build_history_page(self) -> None:
        page = tk.Frame(self.content)
        self._pages["history"] = page

        top = tk.Frame(page)
        top.pack(fill="x", pady=(0, 8))
        tk.Label(top, text="搜尋：").pack(side="left")
        self._hist_search = tk.StringVar()
        self._hist_search.trace_add("write", lambda *_: self.refresh_history())
        tk.Entry(top, textvariable=self._hist_search, width=28).pack(side="left", padx=4)
        tk.Button(top, text="複製選取", command=self._copy_selected_history, relief="groove", padx=8).pack(side="left", padx=4)
        tk.Button(top, text="重新整理", command=self.refresh_history, relief="groove", padx=8).pack(side="left", padx=4)
        tk.Button(top, text="開啟日誌", command=lambda: os.startfile(str(LOG_PATH)) if LOG_PATH.exists() and sys.platform == "win32" else None, relief="groove", padx=8).pack(side="left", padx=4)

        self._hist_list = tk.Listbox(page, font=("Microsoft JhengHei UI", 9), activestyle="none")
        self._hist_list.pack(fill="both", expand=True)

    def refresh_history(self) -> None:
        kw = (self._hist_search.get() or "").strip().lower()
        self._hist_list.delete(0, "end")
        rows = _read_history(150)
        for ln in rows:
            if not kw or kw in ln.lower():
                self._hist_list.insert("end", ln)

    def _copy_selected_history(self) -> None:
        sel = self._hist_list.curselection()
        if not sel:
            return
        line = str(self._hist_list.get(sel[0]))
        # Strip leading [timestamp] [engine] prefixes if present
        if "] " in line:
            parts = line.split("] ")
            text = parts[-1]
        else:
            text = line
        self.clipboard_clear()
        self.clipboard_append(text)
        self.app._flash_status("已複製歷史紀錄")

    # ── Theme Application ────────────────────────────────────
    def apply_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.configure(bg=theme.bg)
        self.sidebar.configure(bg=theme.sidebar_bg)
        self.brand_lbl.configure(bg=theme.sidebar_bg, fg=theme.text)
        self.ver_lbl.configure(bg=theme.sidebar_bg, fg=theme.text_muted)
        self.side_hint.configure(bg=theme.sidebar_bg, fg=theme.text_muted)
        self.content.configure(bg=theme.bg)

        for page in self._pages.values():
            page.configure(bg=theme.bg)
            self._paint_tree(page, theme)

        for tid, btn in self._theme_buttons.items():
            th = THEMES[tid]
            if tid == theme.id:
                btn.configure(bg=th.accent, fg=th.accent_fg, relief="solid", bd=2)
            else:
                btn.configure(bg=th.card_bg, fg=th.text, relief="solid", bd=1)

        self.sync_viz_selection(self.app.cfg.get("visualizer", "siri_halo"))
        self._restyle_nav()

    def _restyle_nav(self) -> None:
        t = self.theme
        for k, btn in self._nav_buttons.items():
            if k == self.current_tab:
                btn.configure(bg=t.accent, fg=t.accent_fg, activebackground=t.accent_hover, activeforeground=t.accent_fg)
            else:
                btn.configure(bg=t.sidebar_bg, fg=t.text, activebackground=t.card_alt, activeforeground=t.text)

    def _paint_tree(self, widget, t: Theme) -> None:
        for child in widget.winfo_children():
            cls = child.winfo_class()
            try:
                if cls == "Frame":
                    if hasattr(child, "_card_title"):
                        child.configure(bg=t.card_bg, highlightbackground=t.border, highlightcolor=t.border, highlightthickness=1, bd=0)
                        child._card_title.configure(bg=t.card_bg, fg=t.accent)
                        child._card_body.configure(bg=t.card_bg)
                        self._paint_tree(child._card_body, t)
                        continue
                    parent_bg = widget.cget("bg")
                    child.configure(bg=parent_bg)
                    self._paint_tree(child, t)
                elif cls == "Label":
                    child.configure(bg=widget.cget("bg"), fg=t.text)
                elif cls in ("Checkbutton", "Radiobutton"):
                    child.configure(
                        bg=widget.cget("bg"), fg=t.text,
                        activebackground=widget.cget("bg"), activeforeground=t.text,
                        selectcolor=t.card_alt,
                    )
                elif cls in ("Entry", "Spinbox"):
                    child.configure(bg=t.input_bg, fg=t.input_fg, insertbackground=t.text, highlightbackground=t.border)
                elif cls in ("Text", "Listbox"):
                    child.configure(bg=t.input_bg, fg=t.input_fg, insertbackground=t.text, highlightbackground=t.border, relief="solid", bd=1)
                elif cls == "Button":
                    if child not in self._theme_buttons.values() and child not in self._viz_buttons.values():
                        child.configure(bg=t.card_alt, fg=t.text, activebackground=t.border, activeforeground=t.text, bd=1)
            except Exception:
                pass


def main() -> None:
    app = VoiceInputApp()
    app.run()


if __name__ == "__main__":
    main()
