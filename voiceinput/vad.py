# -*- coding: utf-8 -*-
"""Lightweight Silero VAD via faster-whisper's bundled ONNX asset (zero torch)."""

from __future__ import annotations

import threading
from typing import Optional

from .runtime import ensure_runtime_on_path, has_local_runtime


class SileroStreamVAD:
    """Real-time 16kHz Silero VAD detector using faster-whisper's ONNX model.

    Falls back gracefully to energy RMS threshold if ONNX model is unavailable.
    """

    WINDOW_SAMPLES = 512  # 32 ms at 16kHz

    def __init__(self, threshold: float = 0.5):
        self.threshold = threshold
        self._lock = threading.Lock()
        self._model = None
        self._state = None
        self._h = None
        self._c = None
        self._context = None
        self._input_names: set = set()
        self._available = False
        self._load_error: Optional[str] = None
        self._init_model()

    def _init_model(self) -> None:
        try:
            ensure_runtime_on_path()
            if not has_local_runtime():
                self._available = False
                self._load_error = "external runtime not downloaded yet"
                return
            from faster_whisper.vad import get_vad_model

            self._model = get_vad_model()
            if hasattr(self._model, "session"):
                self._input_names = {i.name for i in self._model.session.get_inputs()}
            self.reset()
            self._available = True
        except Exception as e:
            self._available = False
            self._load_error = str(e)

    @property
    def available(self) -> bool:
        return self._available

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    def reset(self) -> None:
        """Reset LSTM hidden states before a new utterance."""
        import numpy as np

        with self._lock:
            self._state = np.zeros((2, 1, 128), dtype=np.float32)
            self._h = np.zeros((1, 1, 128), dtype=np.float32)
            self._c = np.zeros((1, 1, 128), dtype=np.float32)
            self._context = np.zeros((1, 64), dtype=np.float32)

    def speech_prob(self, pcm_int16: bytes) -> Optional[float]:
        """Compute speech probability [0.0, 1.0] for one 512-sample (1024-byte) int16 chunk."""
        if not self._available or self._model is None:
            return None
        if len(pcm_int16) != self.WINDOW_SAMPLES * 2:
            return None

        import numpy as np

        audio = np.frombuffer(pcm_int16, dtype=np.int16).astype(np.float32) / 32768.0
        with self._lock:
            try:
                if hasattr(self._model, "session"):
                    inp = np.expand_dims(audio, 0)
                    if self._context is None:
                        self._context = np.zeros((1, 64), dtype=np.float32)
                    x = np.concatenate([self._context, inp], axis=1)

                    if "h" in self._input_names and "c" in self._input_names:
                        # faster-whisper >= 1.2 Silero v6 signature: (input, h, c)
                        ort_inputs = {
                            "input": x,
                            "h": self._h,
                            "c": self._c,
                        }
                        out, hn, cn = self._model.session.run(None, ort_inputs)
                        self._h = hn
                        self._c = cn
                    else:
                        # Older Silero v5 signature: (input, state, sr)
                        ort_inputs = {
                            "input": x,
                            "state": self._state,
                            "sr": np.array(16000, dtype=np.int64),
                        }
                        out, state = self._model.session.run(None, ort_inputs)
                        self._state = state

                    self._context = x[:, -64:]
                    return float(np.squeeze(out))
            except Exception:
                pass
        return None
