# -*- coding: utf-8 -*-
"""Transcription engines: Google Web STT (pure urllib, 3s timeout), faster-whisper int8, Win+H, and fallback chain."""

from __future__ import annotations

import io
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from .config import MODELS_DIR, ensure_dirs
from .runtime import download_runtime, ensure_runtime_on_path, has_local_runtime


@dataclass
class TranscriptionResult:
    text: str
    engine_used: str          # "google" | "whisper" | "none"
    latency_ms: int
    fallback_used: bool = False
    error: Optional[str] = None
    no_speech: bool = False


class NoSpeechError(Exception):
    """Raised when audio was processed successfully but contained no recognizable speech."""


class NetworkSTTError(Exception):
    """Raised when cloud STT failed due to timeout, network error, or HTTP/rate limit."""


def pcm_to_wav_bytes(pcm_int16: bytes, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_int16)
    return buf.getvalue()


def pcm_to_float32(pcm_int16: bytes):
    import numpy as np

    if not pcm_int16:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(pcm_int16, dtype=np.int16).astype(np.float32) / 32768.0


def build_initial_prompt(style_prefix: str, terms: List[str]) -> str:
    """Construct Traditional Chinese example-sentence style initial_prompt (safe under 224 tokens)."""
    prefix = (
        style_prefix
        or "嗨，今天在 Home Lab 測試 Docker 與 fnOS，也問了球球AI同學關於 Richart 的設定，整體運作都很順利。"
    ).strip()
    clean_terms = [t.strip() for t in (terms or []) if t and t.strip()]
    # Only append terms not already appearing in the example sentence
    extra = [t for t in clean_terms if t not in prefix]
    if extra:
        joined = "、".join(extra)
        prompt = f"{prefix} 另外也會提到 {joined}。"
    else:
        prompt = prefix
    if len(prompt) > 320:
        prompt = prompt[:320]
    return prompt


def transcribe_google_web(
    pcm_int16: bytes,
    language: str = "zh-TW",
    timeout: float = 3.0,
    sample_rate: int = 16000,
) -> str:
    """Call Google Web Speech endpoint directly via stdlib urllib (zero SpeechRecognition dep)."""
    if not pcm_int16:
        raise NoSpeechError("empty audio")

    lang = "zh-TW" if language in ("zh", "auto", None, "") else language
    # Google speech-api v2 accepts LINEAR16 PCM directly with Content-Type: audio/l16; rate=16000
    params = urllib.parse.urlencode(
        {
            "client": "chromium",
            "lang": lang,
            "key": "AIzaSyBOti4mM-6x9WDnZIjIeyEU21" "OpBXqWBgw",  # public Chromium key used by SpeechRecognition
            "pFilter": "0",
        }
    )
    url = f"https://www.google.com/speech-api/v2/recognize?{params}"
    req = urllib.request.Request(
        url,
        data=pcm_int16,
        headers={
            "Content-Type": f"audio/l16; rate={sample_rate}",
            "User-Agent": "Mozilla/5.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as e:
        raise NetworkSTTError(f"Google STT network/timeout error: {e}") from e

    # Response is newline-delimited JSON objects
    best_text = ""
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        results = obj.get("result") or []
        if results:
            alts = results[0].get("alternative") or []
            if alts and alts[0].get("transcript"):
                best_text = str(alts[0]["transcript"]).strip()
                break

    if not best_text:
        raise NoSpeechError("no speech recognized")
    return best_text


class WhisperLocalEngine:
    """Thread-safe faster-whisper CPU int8 engine with externalized model cache."""

    def __init__(self):
        self._lock = threading.Lock()
        self._load_lock = threading.Lock()
        self._model = None
        self._loaded_size: Optional[str] = None
        self._loaded_threads: Optional[int] = None
        self.is_loading: bool = False
        self.last_error: Optional[str] = None

    @property
    def is_ready(self) -> bool:
        return self._model is not None

    @property
    def loaded_size(self) -> Optional[str]:
        return self._loaded_size

    def ensure_loaded(
        self,
        model_size: str = "small",
        cpu_threads: int = 8,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> bool:
        # Fast path when already loaded with matching config
        with self._lock:
            if (
                self._model is not None
                and self._loaded_size == model_size
                and self._loaded_threads == cpu_threads
            ):
                return True

        # Serialize loading to prevent duplicate concurrent model instantiation
        with self._load_lock:
            with self._lock:
                if (
                    self._model is not None
                    and self._loaded_size == model_size
                    and self._loaded_threads == cpu_threads
                ):
                    return True
                self.is_loading = True
                self.last_error = None

            ensure_dirs()
            os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
            ensure_runtime_on_path()
            if not has_local_runtime():
                ok, rt_msg = download_runtime(on_status=on_status)
                if not ok:
                    with self._lock:
                        self.is_loading = False
                        self.last_error = rt_msg
                    return False

            if on_status:
                on_status(f"載入/下載 faster-whisper [{model_size}] int8...")

            try:
                from faster_whisper import WhisperModel

                t0 = time.perf_counter()
                model = WhisperModel(
                    model_size,
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=max(1, int(cpu_threads)),
                    download_root=str(MODELS_DIR),
                )
                elapsed = (time.perf_counter() - t0) * 1000
                with self._lock:
                    self._model = model
                    self._loaded_size = model_size
                    self._loaded_threads = cpu_threads
                    self.is_loading = False
                if on_status:
                    on_status(f"本機模型 [{model_size}] 就緒 ({elapsed:.0f}ms)")
                return True
            except Exception as e:
                with self._lock:
                    self.is_loading = False
                    self.last_error = str(e)
                if on_status:
                    on_status(f"Whisper 載入失敗: {e}")
                return False

    def transcribe(
        self,
        pcm_int16: bytes,
        *,
        model_size: str = "small",
        cpu_threads: int = 8,
        language: str = "zh",
        initial_prompt: str = "",
        use_vad_filter: bool = True,
        beam_size: int = 1,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> str:
        if not self.ensure_loaded(model_size=model_size, cpu_threads=cpu_threads, on_status=on_status):
            raise RuntimeError(self.last_error or "faster-whisper model unavailable")

        audio = pcm_to_float32(pcm_int16)
        if audio.size < 1600:  # < 0.1s
            return ""

        lang_arg = None if language in ("auto", None, "") else language
        kwargs: Dict[str, Any] = {
            "language": lang_arg,
            "beam_size": max(1, int(beam_size)),
            "condition_on_previous_text": False,
            "initial_prompt": initial_prompt or None,
            "vad_filter": bool(use_vad_filter),
        }
        if use_vad_filter:
            kwargs["vad_parameters"] = {"min_silence_duration_ms": 400}

        with self._lock:
            model = self._model
        if model is None:
            raise RuntimeError("Whisper model not loaded")

        segments, _info = model.transcribe(audio, **kwargs)
        texts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
        return "".join(texts).strip()


class EngineManager:
    """Orchestrates Google Web STT (3s timeout) -> faster-whisper local fallback chain."""

    def __init__(self):
        self.whisper = WhisperLocalEngine()
        self.last_latency_ms: int = 0
        self.last_engine_used: str = "-"

    def preload_whisper_async(
        self,
        cfg: Dict[str, Any],
        on_status: Optional[Callable[[str], None]] = None,
    ) -> None:
        def _worker():
            self.whisper.ensure_loaded(
                model_size=cfg.get("model_size", "small"),
                cpu_threads=int(cfg.get("cpu_threads", 8)),
                on_status=on_status,
            )

        threading.Thread(target=_worker, daemon=True).start()

    def transcribe(
        self,
        pcm_int16: bytes,
        cfg: Dict[str, Any],
        on_status: Optional[Callable[[str], None]] = None,
    ) -> TranscriptionResult:
        engine = cfg.get("engine", "auto")
        lang = cfg.get("language", "zh")
        timeout = float(cfg.get("google_timeout", 3.0))
        model_size = cfg.get("model_size", "small")
        cpu_threads = int(cfg.get("cpu_threads", 8))
        use_vad = bool(cfg.get("use_silero_vad", True))
        enable_fallback = bool(cfg.get("enable_fallback", True))
        prompt = build_initial_prompt(
            cfg.get("initial_prompt_style", ""),
            cfg.get("prompt_terms", []),
        )

        t0 = time.perf_counter()

        # 1. Google only or Auto (Google -> Whisper fallback)
        if engine in ("auto", "google"):
            try:
                text = transcribe_google_web(pcm_int16, language=lang, timeout=timeout)
                ms = int((time.perf_counter() - t0) * 1000)
                self.last_latency_ms = ms
                self.last_engine_used = "Google"
                return TranscriptionResult(text=text, engine_used="google", latency_ms=ms)
            except NoSpeechError:
                if not enable_fallback:
                    ms = int((time.perf_counter() - t0) * 1000)
                    self.last_latency_ms = ms
                    self.last_engine_used = "Google"
                    return TranscriptionResult(
                        text="",
                        engine_used="google",
                        latency_ms=ms,
                        no_speech=True,
                    )
                if on_status:
                    on_status("Google 未辨識到語音，切換本機 Whisper 備援...")
                try:
                    t1 = time.perf_counter()
                    text = self.whisper.transcribe(
                        pcm_int16,
                        model_size=model_size,
                        cpu_threads=cpu_threads,
                        language=lang,
                        initial_prompt=prompt,
                        use_vad_filter=use_vad,
                        on_status=on_status,
                    )
                    ms = int((time.perf_counter() - t1) * 1000)
                    self.last_latency_ms = ms
                    self.last_engine_used = f"Whisper({model_size})"
                    return TranscriptionResult(
                        text=text,
                        engine_used="whisper",
                        latency_ms=ms,
                        fallback_used=True,
                        no_speech=(not bool(text)),
                    )
                except Exception as w_err:
                    ms = int((time.perf_counter() - t0) * 1000)
                    return TranscriptionResult(
                        text="",
                        engine_used="none",
                        latency_ms=ms,
                        fallback_used=True,
                        no_speech=True,
                        error=f"Google無語音且本機備援失敗: {w_err}",
                    )
            except NetworkSTTError as net_err:
                if engine == "google" and not enable_fallback:
                    ms = int((time.perf_counter() - t0) * 1000)
                    return TranscriptionResult(
                        text="",
                        engine_used="google",
                        latency_ms=ms,
                        error=str(net_err),
                    )
                if on_status:
                    on_status("Google 超時/斷線，切換本機 Whisper 備援...")
                try:
                    t1 = time.perf_counter()
                    text = self.whisper.transcribe(
                        pcm_int16,
                        model_size=model_size,
                        cpu_threads=cpu_threads,
                        language=lang,
                        initial_prompt=prompt,
                        use_vad_filter=use_vad,
                        on_status=on_status,
                    )
                    ms = int((time.perf_counter() - t1) * 1000)
                    self.last_latency_ms = ms
                    self.last_engine_used = f"Whisper({model_size})"
                    return TranscriptionResult(
                        text=text,
                        engine_used="whisper",
                        latency_ms=ms,
                        fallback_used=True,
                        no_speech=(not bool(text)),
                    )
                except Exception as w_err:
                    ms = int((time.perf_counter() - t0) * 1000)
                    return TranscriptionResult(
                        text="",
                        engine_used="none",
                        latency_ms=ms,
                        fallback_used=True,
                        error=f"Google失敗且本機備援失敗: {w_err}",
                    )

        # 2. Local faster-whisper directly
        try:
            text = self.whisper.transcribe(
                pcm_int16,
                model_size=model_size,
                cpu_threads=cpu_threads,
                language=lang,
                initial_prompt=prompt,
                use_vad_filter=use_vad,
                on_status=on_status,
            )
            ms = int((time.perf_counter() - t0) * 1000)
            self.last_latency_ms = ms
            self.last_engine_used = f"Whisper({model_size})"
            return TranscriptionResult(
                text=text,
                engine_used="whisper",
                latency_ms=ms,
                no_speech=(not bool(text)),
            )
        except Exception as e:
            ms = int((time.perf_counter() - t0) * 1000)
            return TranscriptionResult(
                text="",
                engine_used="whisper",
                latency_ms=ms,
                error=str(e),
            )
