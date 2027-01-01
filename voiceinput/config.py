# -*- coding: utf-8 -*-
"""Unified configuration management with backward-compatible PureFast/Fast migration."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any, Dict

APP_DIR = Path.home() / "Documents" / "VoiceTyper"
MODELS_DIR = APP_DIR / "models"
CONFIG_PATH = APP_DIR / "config.json"
LEGACY_PURE_FAST_CONFIG = APP_DIR / "config_pure_fast.json"
LEGACY_FAST_CONFIG = APP_DIR / "config_fast.json"
LOG_PATH = APP_DIR / "transcription_log.txt"
MAX_LOG_BYTES = 1 * 1024 * 1024  # 1 MB rotation limit
LAST_WAV_PATH = APP_DIR / "last_recording.wav"

DEFAULT_PROMPT_TERMS = [
    "球球AI同學",
    "Home Lab",
    "Richart",
    "Docker",
    "fnOS",
    "NAS",
    "Jellyfin",
    "Nginx",
    "OpenClaw",
    "Python",
    "Git",
    "API",
    "Gemini",
    "Claude",
]

DEFAULT_CONFIG: Dict[str, Any] = {
    # Core hardware / hotkey
    "mic_index": -1,
    "hotkey": "f9",
    "hotkey_repeat": "f10",
    "hotkey_history": "f11",
    "record_mode": "toggle",          # "toggle" | "push_to_talk"
    "auto_enter_mode": "none",        # "none" | "enter" | "shift_enter" | "ctrl_enter"
    "vad_mode": "1.5s",               # "none" | "1.0s" | "1.5s" | "2.0s"
    "use_silero_vad": True,           # ONNX Silero VAD for recording auto-stop & whisper vad_filter
    "sensitivity": 1.4,

    # Recognition engine & fallback chain
    "engine": "auto",                 # "auto" (Google->Whisper) | "google" | "whisper" | "winh"
    "model_size": "small",            # "small" | "large-v3-turbo" | "base"
    "cpu_threads": 8,                 # Zen+ 2950X optimal: 6~8
    "language": "zh",                 # "zh" | "en" | "ja" | "auto"
    "google_timeout": 3.0,            # Strict 3s timeout for Google Web STT
    "enable_fallback": True,          # Auto fallback Google -> faster-whisper local
    "initial_prompt_style": "嗨，今天在 Home Lab 測試 Docker 與 fnOS，也問了球球AI同學關於 Richart 的設定，整體運作都很順利。",
    "prompt_terms": list(DEFAULT_PROMPT_TERMS),

    # Phase 2 experimental streaming partial preview (capsule only)
    "enable_partial_preview": False,
    "partial_interval_sec": 1.0,

    # Text polish / AI style
    "ai_style": "smart_polish",       # "raw" | "smart_polish" | "meeting_bullet" | "business_email"
    "filter_fillers": True,
    "auto_punctuation": True,
    "code_switching_polish": True,
    "clean_cjk_spaces": True,
    "enable_voice_commands": False,
    "enable_translation": False,
    "translation_target": "en",

    # Typing / clipboard
    "use_sendinput": True,            # Prefer Win32 SendInput UNICODE (no clipboard touch)
    "sendinput_max_len": 120,         # Longer or multiline text uses safe clipboard restore

    # UI Themes & Visualizers (persisted)
    "theme": "cyber_dark",            # A: cyber_dark | B: light_minimal | C: pro_slate | D: apple_dark | E: apple_light | F: milk_tea
    "visualizer": "siri_halo",        # 01: siri_halo | 02: neon_eq | 03: ring_spectrum | 04: particle_stardust | 05: liquid_ribbon
    "opacity": 0.96,
    "win_x": -1,
    "win_y": -1,

    # System
    "save_log": True,
    "minimize_to_tray": True,

    # Macros & Dictionary
    "macros": {
        "今日日期": "{{DATE}}",
        "現在時間": "{{TIME}}",
        "代辦範本": "### 📋 今日待辦清單\n- [ ] \n- [ ] \n- [ ] ",
        "會議範本": "### 📝 會議紀錄\n- **主題**：\n- **時間**：{{DATETIME}}\n- **決議事項**：\n  1. ",
    },
    "replacements": {
        "派森": "Python",
        "低敏": "DeepMind",
        "球球 ai 同學": "球球AI同學",
        "里查特": "Richart",
    },
    "quick_phrases": [
        "您好，我這邊已收到，稍後回覆您！",
        "麻煩請提供相關截圖或錯誤訊息，我幫您確認。",
        "測試正常，目前所有服務運作順利。",
    ],
}

LEGACY_ENGINE_MAP = {
    "Google 極速雲端": "auto",
    "Whisper 本地離線": "whisper",
    "Windows 內建輸入 (Win+H)": "winh",
}

LEGACY_WAVE_MAP = {
    "equalizer": "neon_eq",
    "sinewave": "liquid_ribbon",
    "aurora": "neon_eq",
    "circle": "siri_halo",
}

LEGACY_THEME_MAP = {
    "ocean": "cyber_dark",
    "cyber": "cyber_dark",
    "dark": "cyber_dark",
    "light": "light_minimal",
}


def ensure_dirs() -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


def _migrate_legacy(raw: Dict[str, Any]) -> Dict[str, Any]:
    data = dict(raw)
    if "engine" in data and data["engine"] in LEGACY_ENGINE_MAP:
        data["engine"] = LEGACY_ENGINE_MAP[data["engine"]]
    if "language" in data and data["language"] is None:
        # Lock zh by default to prevent Whisper auto-detect misclassification on short clips
        data["language"] = "zh"
    if "wave_style" in data and "visualizer" not in data:
        data["visualizer"] = LEGACY_WAVE_MAP.get(data["wave_style"], "siri_halo")
    if "theme" in data and data["theme"] in LEGACY_THEME_MAP:
        data["theme"] = LEGACY_THEME_MAP[data["theme"]]
    # Ensure required prompt terms exist
    terms = data.get("prompt_terms")
    if not isinstance(terms, list) or not terms:
        data["prompt_terms"] = list(DEFAULT_PROMPT_TERMS)
    else:
        for t in ("球球AI同學", "Home Lab", "Richart"):
            if t not in terms:
                terms.insert(0, t)
    return data


def load_config() -> Dict[str, Any]:
    ensure_dirs()
    source: Dict[str, Any] = {}
    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                source = json.load(f)
        except Exception:
            source = {}
    elif LEGACY_PURE_FAST_CONFIG.exists():
        try:
            with open(LEGACY_PURE_FAST_CONFIG, "r", encoding="utf-8") as f:
                source = _migrate_legacy(json.load(f))
        except Exception:
            source = {}
    elif LEGACY_FAST_CONFIG.exists():
        try:
            with open(LEGACY_FAST_CONFIG, "r", encoding="utf-8") as f:
                source = _migrate_legacy(json.load(f))
        except Exception:
            source = {}

    cfg = _deep_merge(DEFAULT_CONFIG, source)
    # Normalize invalid enum values
    if cfg.get("model_size") not in ("small", "large-v3-turbo", "base"):
        cfg["model_size"] = "small"
    if cfg.get("theme") not in ("cyber_dark", "light_minimal", "pro_slate", "apple_dark", "apple_light", "milk_tea"):
        cfg["theme"] = "cyber_dark"
    if cfg.get("visualizer") not in ("siri_halo", "neon_eq", "ring_spectrum", "particle_stardust", "liquid_ribbon"):
        cfg["visualizer"] = "siri_halo"
    if cfg.get("engine") not in ("auto", "google", "whisper", "winh"):
        cfg["engine"] = "auto"
    return cfg


def save_config(cfg: Dict[str, Any]) -> bool:
    ensure_dirs()
    try:
        tmp = CONFIG_PATH.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, CONFIG_PATH)
        return True
    except Exception:
        return False


def append_log(text: str, save_enabled: bool = True) -> None:
    if not save_enabled:
        return
    ensure_dirs()
    try:
        import time

        # Rotate log when it exceeds MAX_LOG_BYTES (keep 1 backup)
        if LOG_PATH.exists() and LOG_PATH.stat().st_size >= MAX_LOG_BYTES:
            bak = LOG_PATH.with_suffix(".txt.1")
            try:
                os.replace(LOG_PATH, bak)
            except Exception:
                pass

        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {text}\n")
    except Exception:
        pass
