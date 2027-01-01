# -*- coding: utf-8 -*-
"""Text post-processing pipeline (oral punctuation, macros, dictionary, fillers, code-switching, AI style)."""

from __future__ import annotations

import datetime
import json
import re
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

FILLERS = ("呃", "那個", "然後", "就是說", "就是", "嗯", "阿", "基本上", "老實說")

VOICE_COMMANDS = {
    "清除文字": "clear",
    "清空文字": "clear",
    "刪除全部": "clear",
    "清除": "clear",
    "全選": "select_all",
    "全選文字": "select_all",
    "貼上": "paste",
    "貼上文字": "paste",
    "送出": "enter",
    "按 Enter": "enter",
    "換行送出": "enter",
}


def detect_voice_command(text: str) -> Optional[str]:
    cleaned = text.strip().rstrip("。，！？.,!?")
    return VOICE_COMMANDS.get(cleaned)


ORAL_PUNCT_MAP = (
    ("換行", "\n"),
    ("句號", "。"),
    ("句點", "。"),
    ("逗號", "，"),
    ("逗點", "，"),
    ("問號", "？"),
    ("驚嘆號", "！"),
    ("冒號", "："),
)


def apply_oral_punctuation(text: str) -> str:
    """Convert spoken punctuation only when standalone or at the end of a phrase."""
    if not text:
        return text
    out = text
    for word, sym in ORAL_PUNCT_MAP:
        # Standalone token surrounded by start/whitespace/punctuation and end/whitespace/punctuation
        out = re.sub(rf"(?:^|(?<=\s)){re.escape(word)}(?=\s|$)", sym, out)
        # Trailing spoken punctuation at end of sentence (e.g. "今天天氣很好句號")
        out = re.sub(rf"{re.escape(word)}\s*$", sym, out)
    return out


def expand_macros(text: str, macros: Dict[str, str]) -> str:
    if not macros or not text:
        return text
    now = datetime.datetime.now()
    out = text.strip()
    for k, v in macros.items():
        if k and k in out:
            val = (
                v.replace("{{DATE}}", now.strftime("%Y-%m-%d"))
                .replace("{{TIME}}", now.strftime("%H:%M"))
                .replace("{{DATETIME}}", now.strftime("%Y-%m-%d %H:%M"))
            )
            out = out.replace(k, val)
    return out


def apply_replacements(text: str, replacements: Dict[str, str]) -> str:
    if not replacements or not text:
        return text
    for k, v in replacements.items():
        if k:
            text = text.replace(k, v)
    return text


def filter_fillers(text: str) -> str:
    """Remove leading fillers ONLY (never delete mid-sentence words like 然後/基本上/老實說)."""
    if not text:
        return text
    t = text.lstrip()
    changed = True
    while changed and t:
        changed = False
        for f in FILLERS:
            if t.startswith(f):
                rest = t[len(f):]
                # Strip only if standalone or followed by pause punctuation/space
                if not rest or rest[0] in ("，", ",", "、", " ", "。", "！", "？"):
                    t = rest.lstrip("，,、 ")
                    changed = True
                    break
    return t


def polish_code_switching(text: str) -> str:
    if not text:
        return text
    text = re.sub(r"([\u4e00-\u9fa5])([a-zA-Z0-9])", r"\1 \2", text)
    text = re.sub(r"([a-zA-Z0-9])([\u4e00-\u9fa5])", r"\1 \2", text)
    return text


def clean_cjk_spaces(text: str) -> str:
    if not text:
        return text
    pattern = r"(?<=[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af])\s+(?=[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af])"
    return re.sub(pattern, "", text)


_CLAUSE_STARTERS = ("但是", "不過", "而且", "所以", "因為", "雖然", "另外", "同時", "因此", "然後")
_QUESTION_ENDINGS = ("嗎", "呢", "對不對", "是不是", "好不好", "可不可以", "能不能", "有沒有", "嗎啊")


def apply_auto_punctuation(text: str) -> str:
    """Lightweight rule-based comma/period/question-mark insertion without touching existing punctuation."""
    if not text or not text.strip():
        return text
    out = text.strip()
    # Skip if user already has explicit multi-clause punctuation or newlines
    lines = out.splitlines()
    result_lines = []
    for line in lines:
        s = line.strip()
        if not s:
            result_lines.append("")
            continue
        # Insert comma before common conjunctions only when sufficiently long from last punctuation
        if len(s) >= 12:
            for conj in _CLAUSE_STARTERS:
                s = re.sub(
                    rf"(?<=[\u4e00-\u9fff a-zA-Z0-9]{{6}})(?<![，。！？；：、\s])({re.escape(conj)})",
                    r"，\1",
                    s,
                )
        # Ensure sentence-ending punctuation if missing
        if not s.endswith(("。", "！", "？", "，", "；", "：", ".", "!", "?", ";", ":")):
            if s.endswith(_QUESTION_ENDINGS) or any(q in s for q in ("什麼", "怎麼", "為什麼", "請問")):
                s += "？"
            else:
                s += "。"
        result_lines.append(s)
    return "\n".join(result_lines)


def apply_ai_style(text: str, style: str) -> str:
    if style == "raw" or not text.strip():
        return text
    t = text.strip()
    if style == "smart_polish":
        if not t.endswith(("。", "！", "？", ".", "!", "?")):
            t += "。"
        return t
    if style == "meeting_bullet":
        parts = [p.strip() for p in re.split(r"[。！？\n]", t) if p.strip()]
        return "\n".join(f"- {p}" for p in parts) if parts else t
    if style == "business_email":
        if not t.endswith(("。", "！", "？", ".", "!", "?")):
            t += "。"
        return f"您好，\n\n{t}\n\n祝 順心\n"
    return text


def translate_text(text: str, target_lang: str = "en", timeout: float = 4.0) -> str:
    try:
        encoded = urllib.parse.quote(text)
        url = (
            "https://translate.googleapis.com/translate_a/single"
            f"?client=gtx&sl=auto&tl={target_lang}&dt=t&q={encoded}"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return "".join(item[0] for item in data[0] if item and item[0])
    except Exception:
        return text


def process_text(text: str, cfg: Dict[str, Any]) -> str:
    if not text:
        return ""
    out = apply_oral_punctuation(text)
    out = expand_macros(out, cfg.get("macros", {}))
    out = apply_replacements(out, cfg.get("replacements", {}))
    if cfg.get("filter_fillers", True):
        out = filter_fillers(out)
    if cfg.get("code_switching_polish", True):
        out = polish_code_switching(out)
    if cfg.get("enable_translation", False):
        out = translate_text(out, cfg.get("translation_target", "en"))
    if cfg.get("clean_cjk_spaces", True):
        out = clean_cjk_spaces(out)
    if cfg.get("auto_punctuation", True) and cfg.get("ai_style", "smart_polish") != "raw":
        out = apply_auto_punctuation(out)
    out = apply_ai_style(out, cfg.get("ai_style", "smart_polish"))
    return out
