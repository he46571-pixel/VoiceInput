# -*- coding: utf-8 -*-
"""6 complete UI themes (A–F) with exact palettes and color utilities."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class Theme:
    id: str
    code: str
    name: str
    bg: str
    sidebar_bg: str
    card_bg: str
    card_alt: str
    border: str
    text: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_fg: str
    accent_alt: str
    danger: str
    warning: str
    capsule_bg: str
    capsule_border: str
    capsule_glow: str
    capsule_text: str
    capsule_badge_bg: str
    capsule_badge_fg: str
    input_bg: str
    input_fg: str
    show_latency: bool
    is_dark: bool
    corner_radius: int
    wave_palette: Tuple[str, ...]
    ribbon_palette: Tuple[str, str, str]
    transparent_key: str  # Chroma key color for rounded corners on Windows


THEMES: Dict[str, Theme] = {
    # A 賽博深色玻璃（深炭黑 + 霓虹綠青）
    "cyber_dark": Theme(
        id="cyber_dark",
        code="A",
        name="A 賽博深色玻璃",
        bg="#0e1116",
        sidebar_bg="#0a0d12",
        card_bg="#161b24",
        card_alt="#1d2431",
        border="#273244",
        text="#f2f6fc",
        text_muted="#8b9ab0",
        accent="#00e676",
        accent_hover="#00f584",
        accent_fg="#06160e",
        accent_alt="#00f0ff",
        danger="#ff1744",
        warning="#ffd600",
        capsule_bg="#0d1117",
        capsule_border="#00e676",
        capsule_glow="#00f0ff",
        capsule_text="#f2f6fc",
        capsule_badge_bg="#1a2433",
        capsule_badge_fg="#00f0ff",
        input_bg="#0b0f14",
        input_fg="#f2f6fc",
        show_latency=True,
        is_dark=True,
        corner_radius=26,
        wave_palette=("#00f0ff", "#00e676", "#39ffb6", "#00b8d4", "#64ffda", "#1de9b6"),
        ribbon_palette=("#00f0ff", "#00e676", "#7c4dff"),
        transparent_key="#010203",
    ),
    # B 淺色簡約（白 + 藍）
    "light_minimal": Theme(
        id="light_minimal",
        code="B",
        name="B 淺色簡約",
        bg="#f8fafc",
        sidebar_bg="#f1f5f9",
        card_bg="#ffffff",
        card_alt="#eff6ff",
        border="#dbe4f0",
        text="#0f172a",
        text_muted="#64748b",
        accent="#2563eb",
        accent_hover="#1d4ed8",
        accent_fg="#ffffff",
        accent_alt="#3b82f6",
        danger="#ef4444",
        warning="#f59e0b",
        capsule_bg="#ffffff",
        capsule_border="#2563eb",
        capsule_glow="#60a5fa",
        capsule_text="#0f172a",
        capsule_badge_bg="#e0edff",
        capsule_badge_fg="#1d4ed8",
        input_bg="#f8fafc",
        input_fg="#0f172a",
        show_latency=False,
        is_dark=False,
        corner_radius=26,
        wave_palette=("#2563eb", "#3b82f6", "#60a5fa", "#0ea5e9", "#38bdf8", "#1d4ed8"),
        ribbon_palette=("#2563eb", "#0ea5e9", "#6366f1"),
        transparent_key="#ff00fe",
    ),
    # C 深色專業儀表板（板岩 + 青綠，含延遲 ms）
    "pro_slate": Theme(
        id="pro_slate",
        code="C",
        name="C 深色專業儀表板",
        bg="#0f172a",
        sidebar_bg="#0b1120",
        card_bg="#1e293b",
        card_alt="#253349",
        border="#334155",
        text="#f1f5f9",
        text_muted="#94a3b8",
        accent="#14b8a6",
        accent_hover="#2dd4bf",
        accent_fg="#042f2e",
        accent_alt="#22d3ee",
        danger="#f43f5e",
        warning="#fbbf24",
        capsule_bg="#0f172a",
        capsule_border="#14b8a6",
        capsule_glow="#22d3ee",
        capsule_text="#f1f5f9",
        capsule_badge_bg="#1e293b",
        capsule_badge_fg="#2dd4bf",
        input_bg="#0b1120",
        input_fg="#f1f5f9",
        show_latency=True,
        is_dark=True,
        corner_radius=22,
        wave_palette=("#14b8a6", "#2dd4bf", "#22d3ee", "#06b6d4", "#34d399", "#0ea5e9"),
        ribbon_palette=("#14b8a6", "#22d3ee", "#6366f1"),
        transparent_key="#010203",
    ),
    # D 蘋果黑（純黑 #000 + 深灰分組列 + Apple 藍 #0a84ff，毛玻璃大圓角）
    "apple_dark": Theme(
        id="apple_dark",
        code="D",
        name="D 蘋果黑",
        bg="#000000",
        sidebar_bg="#111113",
        card_bg="#1c1c1e",
        card_alt="#2c2c2e",
        border="#38383a",
        text="#ffffff",
        text_muted="#8e8e93",
        accent="#0a84ff",
        accent_hover="#409cff",
        accent_fg="#ffffff",
        accent_alt="#64d2ff",
        danger="#ff453a",
        warning="#ffd60a",
        capsule_bg="#0a0a0c",
        capsule_border="#0a84ff",
        capsule_glow="#64d2ff",
        capsule_text="#ffffff",
        capsule_badge_bg="#1c1c1e",
        capsule_badge_fg="#0a84ff",
        input_bg="#2c2c2e",
        input_fg="#ffffff",
        show_latency=True,
        is_dark=True,
        corner_radius=29,
        wave_palette=("#0a84ff", "#64d2ff", "#5e5ce6", "#bf5af2", "#30d158", "#0a84ff"),
        ribbon_palette=("#bf5af2", "#ff375f", "#0a84ff"),
        transparent_key="#010203",
    ),
    # E 蘋果白（純白 + 淺灰 #f2f2f7 + Apple 藍 #007aff）
    "apple_light": Theme(
        id="apple_light",
        code="E",
        name="E 蘋果白",
        bg="#f2f2f7",
        sidebar_bg="#e9e9ef",
        card_bg="#ffffff",
        card_alt="#f2f2f7",
        border="#d1d1d6",
        text="#1c1c1e",
        text_muted="#6e6e73",
        accent="#007aff",
        accent_hover="#0066d6",
        accent_fg="#ffffff",
        accent_alt="#5ac8fa",
        danger="#ff3b30",
        warning="#ff9500",
        capsule_bg="#ffffff",
        capsule_border="#007aff",
        capsule_glow="#5ac8fa",
        capsule_text="#1c1c1e",
        capsule_badge_bg="#f2f2f7",
        capsule_badge_fg="#007aff",
        input_bg="#f2f2f7",
        input_fg="#1c1c1e",
        show_latency=False,
        is_dark=False,
        corner_radius=29,
        wave_palette=("#007aff", "#5ac8fa", "#5856d6", "#af52de", "#007aff", "#32ade6"),
        ribbon_palette=("#af52de", "#ff2d55", "#007aff"),
        transparent_key="#ff00fe",
    ),
    # F 奶茶色（奶油 #faf6ef + 奶茶 #d8c3a5 + 焦糖棕 #b08968）
    "milk_tea": Theme(
        id="milk_tea",
        code="F",
        name="F 奶茶色",
        bg="#faf6ef",
        sidebar_bg="#f1e8db",
        card_bg="#ffffff",
        card_alt="#f5ede1",
        border="#d8c3a5",
        text="#4a3728",
        text_muted="#8c735c",
        accent="#b08968",
        accent_hover="#9c7352",
        accent_fg="#ffffff",
        accent_alt="#d4a373",
        danger="#c95b48",
        warning="#d19a3d",
        capsule_bg="#faf6ef",
        capsule_border="#b08968",
        capsule_glow="#d8c3a5",
        capsule_text="#4a3728",
        capsule_badge_bg="#efe3d2",
        capsule_badge_fg="#7f5539",
        input_bg="#f5ede1",
        input_fg="#4a3728",
        show_latency=False,
        is_dark=False,
        corner_radius=26,
        wave_palette=("#b08968", "#d4a373", "#d8c3a5", "#9c6644", "#ddb892", "#7f5539"),
        ribbon_palette=("#b08968", "#d4a373", "#e6ccb2"),
        transparent_key="#ff00fe",
    ),
}

THEME_ORDER: List[str] = [
    "cyber_dark",
    "light_minimal",
    "pro_slate",
    "apple_dark",
    "apple_light",
    "milk_tea",
]


def get_theme(theme_id: str) -> Theme:
    return THEMES.get(theme_id, THEMES["cyber_dark"])


def theme_choices() -> List[Tuple[str, str]]:
    """Returns list of (id, display_name) in order A–F."""
    return [(tid, THEMES[tid].name) for tid in THEME_ORDER]


def hex_to_rgb(color: str) -> Tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def blend_hex(c1: str, c2: str, t: float) -> str:
    """Blend hex c1 -> c2 by t in [0, 1]."""
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    r = int(r1 + (r2 - r1) * t)
    g = int(g1 + (g2 - g1) * t)
    b = int(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"
