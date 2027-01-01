# -*- coding: utf-8 -*-
"""5 glowing full-capsule audio visualizers (01–05) rendered on Tkinter Canvas."""

from __future__ import annotations

import math
import random
from typing import List, Tuple

from .themes import Theme, blend_hex

VISUALIZERS: List[Tuple[str, str]] = [
    ("siri_halo", "01 Siri 光暈波"),
    ("neon_eq", "02 霓虹等化器"),
    ("ring_spectrum", "03 環形頻譜"),
    ("particle_stardust", "04 粒子星塵"),
    ("liquid_ribbon", "05 液態絲帶"),
]


class _StarParticle:
    __slots__ = ("x", "phase", "speed", "size", "drift", "color_idx")

    def __init__(self, idx: int, count: int):
        self.x = (idx + 0.5) / count
        self.phase = random.uniform(0.0, math.tau)
        self.speed = random.uniform(0.6, 1.8)
        self.size = random.uniform(1.6, 3.6)
        self.drift = random.uniform(-0.8, 0.8)
        self.color_idx = idx


class VisualizerRenderer:
    """Renders full-bleed glowing audio spectrum inside the floating capsule."""

    def __init__(self):
        self.particles = [_StarParticle(i, 42) for i in range(42)]
        self.peaks = [0.0] * 28

    def render(
        self,
        canvas,
        style: str,
        theme: Theme,
        phase: float,
        volume: float,
        state: str,  # "idle" | "recording" | "transcribing" | "testing"
        width: int,
        height: int,
        x0: int = 0,
        y0: int = 0,
    ) -> None:
        canvas.delete("viz")
        cx = x0 + width / 2.0
        cy = y0 + height / 2.0
        active = state in ("recording", "testing")
        busy = state == "transcribing"
        vol = max(0.0, min(1.0, volume))

        if style == "neon_eq":
            self._draw_neon_eq(canvas, theme, phase, vol, active, busy, x0, y0, width, height)
        elif style == "ring_spectrum":
            self._draw_ring_spectrum(canvas, theme, phase, vol, active, busy, cx, cy, min(width, height))
        elif style == "particle_stardust":
            self._draw_particle_stardust(canvas, theme, phase, vol, active, busy, x0, y0, width, height)
        elif style == "liquid_ribbon":
            self._draw_liquid_ribbon(canvas, theme, phase, vol, active, busy, x0, y0, width, height)
        else:
            self._draw_siri_halo(canvas, theme, phase, vol, active, busy, x0, y0, width, height)

    # ── 01 Siri 光暈波 ───────────────────────────────────────
    def _draw_siri_halo(self, canvas, theme: Theme, phase: float, vol: float, active: bool, busy: bool, x0: int, y0: int, w: int, h: int) -> None:
        cy = y0 + h * 0.50
        p = theme.wave_palette
        c_glow = theme.warning if busy else (theme.danger if active and vol > 0.85 else p[0])

        # Ambient horizontal halo glow
        glow_h = (h * 0.42) * (0.45 + vol * 0.55 if active else (0.35 if busy else 0.18))
        for layer, alpha in ((3, 0.14), (2, 0.24), (1, 0.36)):
            col = blend_hex(theme.capsule_bg, c_glow, alpha)
            lh = glow_h * (1.0 + layer * 0.25)
            pad = w * 0.04
            canvas.create_oval(x0 + pad, cy - lh, x0 + w - pad, cy + lh, fill=col, outline="", tags="viz")

        # Multi-layered sine halo ribbons filling full capsule width
        layers = [
            (theme.warning if busy else p[0], 0.032, 1.8, 1.0, 4.0),
            (p[2 % len(p)], 0.025, -1.5, 0.85, 3.0),
            (p[3 % len(p)], 0.040, 2.3, 0.72, 2.4),
            (p[1 % len(p)], 0.020, -1.1, 0.92, 2.6),
        ]
        amp_base = h * (0.14 + vol * 0.36) if active else (h * 0.18 if busy else h * 0.065)
        step = 5
        for col, freq, spd, mult, width in layers:
            pts = []
            for dx in range(0, w + step, step):
                t = max(0.0, min(1.0, dx / max(1, w)))
                env = max(0.0, math.sin(t * math.pi)) ** 1.15
                y = cy + math.sin(dx * freq + phase * spd) * amp_base * mult * env
                pts.extend((x0 + dx, y))
            if len(pts) >= 4:
                # Outer soft glow
                canvas.create_line(
                    pts,
                    fill=blend_hex(theme.capsule_bg, col, 0.45),
                    width=width + 5.0,
                    smooth=True,
                    capstyle="round",
                    tags="viz",
                )
                # Core crisp ribbon
                canvas.create_line(
                    pts,
                    fill=col,
                    width=width,
                    smooth=True,
                    capstyle="round",
                    tags="viz",
                )

    # ── 02 霓虹等化器（柱狀＋倒影發光）─────────────────────────
    def _draw_neon_eq(self, canvas, theme: Theme, phase: float, vol: float, active: bool, busy: bool, x0: int, y0: int, w: int, h: int) -> None:
        bars = 28
        baseline = y0 + h * 0.64
        max_up = h * 0.56
        max_ref = h * 0.28
        gap = 3.0
        bar_w = max(2.5, (w - (bars - 1) * gap) / bars)
        palette = theme.wave_palette

        # Subtle glowing horizon line
        canvas.create_line(
            x0, baseline, x0 + w, baseline,
            fill=blend_hex(theme.capsule_bg, theme.accent, 0.45),
            width=1.0, tags="viz",
        )

        for i in range(bars):
            t = i / max(1, bars - 1)
            col = theme.warning if busy else palette[i % len(palette)]
            if active:
                wave = (math.sin(phase * 2.4 + i * 0.48) + 1.0) * 0.5
                center_bias = 0.45 + 0.55 * math.sin(t * math.pi)
                raw = (vol * 0.78 + wave * 0.30) * center_bias
                raw = min(1.0, max(0.08, raw))
            elif busy:
                raw = 0.18 + 0.45 * ((math.sin(phase * 3.4 + i * 0.45) + 1.0) * 0.5)
            else:
                raw = 0.08 + 0.12 * ((math.sin(phase * 0.8 + i * 0.35) + 1.0) * 0.5)

            self.peaks[i] = max(raw, self.peaks[i] - 0.035)
            bh = raw * max_up
            rh = bh * (max_ref / max_up)
            bx = x0 + i * (bar_w + gap)
            mx = bx + bar_w * 0.5

            # Outer neon glow halo
            canvas.create_line(
                mx, baseline - bh - 1, mx, baseline - 1,
                fill=blend_hex(theme.capsule_bg, col, 0.32),
                width=bar_w + 4.0, capstyle="round", tags="viz",
            )
            # Main bar
            canvas.create_line(
                mx, baseline - bh, mx, baseline,
                fill=col, width=bar_w, capstyle="round", tags="viz",
            )
            # Peak dot
            if active and self.peaks[i] > 0.16:
                py = baseline - self.peaks[i] * max_up - 3
                canvas.create_oval(
                    mx - bar_w * 0.45, py - 1.5, mx + bar_w * 0.45, py + 1.5,
                    fill="#ffffff" if theme.is_dark else col, outline="", tags="viz",
                )
            # Mirror reflection below baseline (faded)
            ref_col = blend_hex(theme.capsule_bg, col, 0.38 if active else 0.18)
            canvas.create_line(
                mx, baseline + 1.5, mx, baseline + 1.5 + rh,
                fill=ref_col, width=bar_w, capstyle="round", tags="viz",
            )

    # ── 03 環形頻譜（麥克風外圈頻譜環）──────────────────────────
    def _draw_ring_spectrum(self, canvas, theme: Theme, phase: float, vol: float, active: bool, busy: bool, cx: float, cy: float, size: float) -> None:
        base_r = max(12.0, size * 0.25)
        max_len = max(7.0, size * 0.22)
        accent = theme.warning if busy else (theme.danger if active else theme.accent)
        palette = theme.wave_palette

        # Ambient halo ring
        glow_r = base_r + (vol * 10.0 + math.sin(phase * 2.4) * 2.5 if active else 3.0)
        for mult, alpha in ((1.35, 0.16), (1.15, 0.30)):
            gr = glow_r * mult
            canvas.create_oval(
                cx - gr, cy - gr, cx + gr, cy + gr,
                fill="", outline=blend_hex(theme.capsule_bg, accent, alpha),
                width=2.0, tags="viz",
            )

        # Radial spectrum bars around microphone
        spokes = 28
        for i in range(spokes):
            ang = (i / spokes) * math.tau + phase * (0.4 if active else 0.12)
            if active:
                wave = (math.sin(phase * 3.0 + i * 0.7) + 1.0) * 0.5
                ln = 3.0 + (vol * 0.8 + wave * 0.28) * max_len
            elif busy:
                wave = (math.sin(phase * 4.0 + i * 0.55) + 1.0) * 0.5
                ln = 3.0 + wave * max_len * 0.65
            else:
                ln = 2.5 + 2.5 * ((math.sin(phase * 0.9 + i * 0.4) + 1.0) * 0.5)

            col = theme.warning if busy else palette[i % len(palette)]
            x1 = cx + math.cos(ang) * base_r
            y1 = cy + math.sin(ang) * base_r
            x2 = cx + math.cos(ang) * (base_r + ln)
            y2 = cy + math.sin(ang) * (base_r + ln)
            canvas.create_line(x1, y1, x2, y2, fill=col, width=2.4, capstyle="round", tags="viz")

        # Inner core disc + crisp mic glyph
        canvas.create_oval(
            cx - base_r + 2, cy - base_r + 2, cx + base_r - 2, cy + base_r - 2,
            fill=blend_hex(theme.capsule_bg, accent, 0.22), outline=accent, width=1.4, tags="viz",
        )
        # Minimal mic capsule
        mw, mh = 4.0, 5.5
        mic_col = "#ffffff" if theme.is_dark else theme.text
        canvas.create_oval(cx - mw, cy - mh - 1, cx + mw, cy + 1, fill=mic_col, outline="", tags="viz")
        canvas.create_arc(cx - mw - 2.5, cy - 4, cx + mw + 2.5, cy + mh - 0.5, start=180, extent=180, style="arc", outline=mic_col, width=1.5, tags="viz")
        canvas.create_line(cx, cy + mh - 0.5, cx, cy + mh + 3, fill=mic_col, width=1.5, tags="viz")

    # ── 04 粒子星塵（粒子點波）────────────────────────────────
    def _draw_particle_stardust(self, canvas, theme: Theme, phase: float, vol: float, active: bool, busy: bool, x0: int, y0: int, w: int, h: int) -> None:
        cy = y0 + h * 0.5
        palette = theme.wave_palette
        amp = h * (0.14 + vol * 0.34) if active else (h * 0.18 if busy else h * 0.08)

        # Subtle center shimmer thread
        pts = []
        for dx in range(0, w + 8, 8):
            t = max(0.0, min(1.0, dx / max(1, w)))
            env = max(0.0, math.sin(t * math.pi))
            pts.extend((x0 + dx, cy + math.sin(dx * 0.03 + phase * 1.6) * amp * 0.45 * env))
        if len(pts) >= 4:
            canvas.create_line(
                pts,
                fill=blend_hex(theme.capsule_bg, theme.accent_alt, 0.28),
                width=1.5, smooth=True, tags="viz",
            )

        for pt in self.particles:
            t = pt.x
            px = x0 + t * w
            env = math.sin(t * math.pi)
            osc = math.sin(phase * pt.speed * (2.2 if active else 0.9) + pt.phase)
            py = cy + osc * amp * env + math.cos(phase * 0.7 + pt.phase) * (2.0 + vol * 4.0 * pt.drift)
            r = pt.size * (0.8 + vol * 0.85 if active else (0.9 if busy else 0.65))
            col = theme.warning if busy else palette[pt.color_idx % len(palette)]

            # Soft glow halo
            canvas.create_oval(
                px - r * 1.9, py - r * 1.9, px + r * 1.9, py + r * 1.9,
                fill=blend_hex(theme.capsule_bg, col, 0.28), outline="", tags="viz",
            )
            # Star dot
            canvas.create_oval(px - r, py - r, px + r, py + r, fill=col, outline="", tags="viz")

    # ── 05 液態絲帶（紫粉橘漸層絲帶波）─────────────────────────
    def _draw_liquid_ribbon(self, canvas, theme: Theme, phase: float, vol: float, active: bool, busy: bool, x0: int, y0: int, w: int, h: int) -> None:
        cy = y0 + h * 0.5
        # Always rich purple-pink-orange gradient ribbon aesthetic
        c_purple, c_pink, c_orange = ("#9d4edd", "#ff3b9a", "#ff8c42")
        if busy:
            c_purple, c_pink, c_orange = (theme.warning, "#ffab00", "#ffd54f")

        ribbons = [
            (c_purple, 0.022, 1.5, 1.15, 0.0),
            (c_pink, 0.028, -1.9, 0.95, 1.3),
            (c_orange, 0.019, 1.2, 0.85, 2.6),
        ]
        amp_base = h * (0.16 + vol * 0.34) if active else (h * 0.20 if busy else h * 0.09)
        step = 5

        for col, freq, spd, mult, offset in ribbons:
            pts = []
            for dx in range(0, w + step, step):
                t = dx / max(1, w)
                env = math.sin(t * math.pi)
                y = cy + math.sin(dx * freq + phase * spd + offset) * amp_base * mult * env
                pts.extend((x0 + dx, y))
            if len(pts) >= 4:
                # Wide translucent body
                canvas.create_line(
                    pts,
                    fill=blend_hex(theme.capsule_bg, col, 0.30),
                    width=11.0 if active else 7.5,
                    smooth=True, capstyle="round", tags="viz",
                )
                # Mid ribbon
                canvas.create_line(
                    pts,
                    fill=blend_hex(theme.capsule_bg, col, 0.72),
                    width=4.6,
                    smooth=True, capstyle="round", tags="viz",
                )
                # Bright specular crest
                canvas.create_line(
                    pts,
                    fill=blend_hex(col, "#ffffff", 0.35 if theme.is_dark else 0.15),
                    width=1.6,
                    smooth=True, capstyle="round", tags="viz",
                )
