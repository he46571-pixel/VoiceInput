# -*- coding: utf-8 -*-
"""External ML runtime manager for VoiceInputLite (zero system pip/python required).

Downloads pinned Python 3.11 win_amd64 / pure-Python wheels directly from PyPI into
%USERPROFILE%\\Documents\\VoiceTyper\\runtime on first offline/fallback use:
- Verifies SHA-256 digest against PyPI JSON metadata (aborts & deletes on mismatch)
- Safe Zip extraction with Zip-Slip path traversal protection
- Versions pinned to match the full bundled build (faster-whisper 1.2.1 / Silero VAD v6)
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from .config import APP_DIR

RUNTIME_DIR = APP_DIR / "runtime"
MARKER_FILE = RUNTIME_DIR / ".runtime_ready"

# Pinned to match the exact versions verified in the full bundled build (.venv)
RUNTIME_PACKAGES: List[Tuple[str, str]] = [
    ("numpy", "2.4.6"),
    ("ctranslate2", "4.9.5"),
    ("av", "19.2.0"),
    ("onnxruntime", "1.32.0"),
    ("flatbuffers", "26.12.11"),
    ("protobuf", "7.37.1"),
    ("tokenizers", "0.23.3"),
    ("huggingface-hub", "2.9.0"),
    ("filelock", "4.7.0"),
    ("fsspec", "2026.9.0"),
    ("packaging", "26.4"),
    ("pyyaml", "6.0.5"),
    ("tqdm", "4.70.2"),
    ("colorama", "0.4.6"),
    ("typing-extensions", "4.16.0"),
    ("anyio", "4.17.0"),
    ("h11", "0.16.0"),
    ("idna", "3.22"),
    ("truststore", "0.10.5"),
    ("click", "8.5.1"),
    ("httpcore2", "2.18.4"),
    ("httpx2", "2.18.4"),
    ("faster-whisper", "1.2.1"),
]

_download_lock = threading.Lock()
_dll_handles: List[object] = []


def ensure_runtime_on_path() -> None:
    """Attach Documents\\VoiceTyper\\runtime to sys.path and Windows DLL search dirs."""
    if not RUNTIME_DIR.exists():
        return
    rt_str = str(RUNTIME_DIR)
    if rt_str not in sys.path:
        sys.path.insert(0, rt_str)

    if sys.platform == "win32":
        cur_path = os.environ.get("PATH", "")
        add_paths: List[str] = []
        for sub in ("numpy.libs", "av.libs", "ctranslate2", os.path.join("onnxruntime", "capi")):
            d = RUNTIME_DIR / sub
            if d.is_dir():
                ds = str(d)
                if ds not in cur_path:
                    add_paths.append(ds)
                if hasattr(os, "add_dll_directory"):
                    try:
                        _dll_handles.append(os.add_dll_directory(ds))
                    except Exception:
                        pass
        if add_paths:
            os.environ["PATH"] = os.pathsep.join(add_paths) + os.pathsep + cur_path


def is_bundled_runtime() -> bool:
    """Return True if full ML libs are bundled directly with the app."""
    import importlib.util

    return (
        importlib.util.find_spec("faster_whisper") is not None
        and importlib.util.find_spec("ctranslate2") is not None
        and importlib.util.find_spec("onnxruntime") is not None
        and importlib.util.find_spec("numpy") is not None
    )


def has_local_runtime() -> bool:
    """Check if local Whisper + VAD runtime is available (bundled or downloaded)."""
    ensure_runtime_on_path()
    if is_bundled_runtime():
        return True
    if not MARKER_FILE.exists():
        return False
    return (RUNTIME_DIR / "faster_whisper").is_dir() and (RUNTIME_DIR / "ctranslate2").is_dir()


def runtime_disk_size_mb() -> float:
    if not RUNTIME_DIR.exists():
        return 0.0
    total = 0
    for p in RUNTIME_DIR.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return round(total / (1024 * 1024), 1)


def _pick_wheel(pkg: str, version: str, timeout: float = 15.0) -> Tuple[str, str, str]:
    """Return (wheel_url, expected_sha256, filename) from PyPI JSON metadata."""
    url = f"https://pypi.org/pypi/{pkg}/{version}/json"
    req = urllib.request.Request(url, headers={"User-Agent": "VoiceInputLite/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    urls = data.get("urls") or []
    wheels = [u for u in urls if u.get("packagetype") == "bdist_wheel" and u.get("filename", "").endswith(".whl")]

    # Priority: exact cp311 win_amd64 -> abi3 win_amd64 -> py3-none-any
    for pattern in ("cp311-cp311-win_amd64", "abi3-win_amd64", "py3-none-any", "py2.py3-none-any"):
        for w in wheels:
            fname = str(w.get("filename", ""))
            if pattern in fname:
                sha256 = str((w.get("digests") or {}).get("sha256", "")).strip().lower()
                if len(sha256) != 64:
                    raise RuntimeError(f"PyPI 缺少有效的 sha256 digest: {pkg}=={version} ({fname})")
                return str(w["url"]), sha256, fname
    raise RuntimeError(f"找不到相容的 Python 3.11 win_amd64 wheel: {pkg}=={version}")


def _verify_sha256(file_path: Path, expected_sha256: str) -> None:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    actual = h.hexdigest().lower()
    if actual != expected_sha256.lower():
        try:
            file_path.unlink()
        except OSError:
            pass
        raise RuntimeError(
            f"SHA-256 驗證失敗（檔案已刪除）：{file_path.name} expected={expected_sha256[:12]}... actual={actual[:12]}..."
        )


def _safe_extract_zip(zf: zipfile.ZipFile, dest_dir: Path) -> None:
    """Extract zip members safely, blocking any Zip-Slip path traversal."""
    dest_root = dest_dir.resolve()
    # Pre-validate every member before writing anything
    for info in zf.infolist():
        name = info.filename
        if name.startswith(("/", "\\")) or ":" in Path(name).drive:
            raise RuntimeError(f"偵測到不安全的壓縮檔絕對路徑：{name}")
        target = (dest_root / name).resolve()
        try:
            target.relative_to(dest_root)
        except ValueError as e:
            raise RuntimeError(f"偵測到路徑穿越攻擊 (Zip-Slip)：{name}") from e

    # Extract validated members individually
    for info in zf.infolist():
        target = (dest_root / info.filename).resolve()
        if info.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info, "r") as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)


def download_runtime(
    on_status: Optional[Callable[[str], None]] = None,
    timeout: float = 30.0,
) -> Tuple[bool, str]:
    """Download, verify SHA-256, and safely extract external ML runtime.

    Returns (ok, message). Failure never affects Google Web STT main engine.
    """
    if has_local_runtime():
        return True, "本機推論 runtime 已就緒"

    if not _download_lock.acquire(blocking=False):
        return False, "外置 runtime 正在下載中，請稍候"

    tmp_dir = RUNTIME_DIR / "_tmp_wheels"
    try:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        tmp_dir.mkdir(parents=True, exist_ok=True)

        total = len(RUNTIME_PACKAGES)
        for idx, (pkg, ver) in enumerate(RUNTIME_PACKAGES, start=1):
            if on_status:
                on_status(f"下載本機推論元件 ({idx}/{total})：{pkg} {ver}...")
            whl_url, expected_sha256, fname = _pick_wheel(pkg, ver, timeout=timeout)
            whl_path = tmp_dir / fname
            req = urllib.request.Request(whl_url, headers={"User-Agent": "VoiceInputLite/2.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp, open(whl_path, "wb") as out:
                shutil.copyfileobj(resp, out)

            _verify_sha256(whl_path, expected_sha256)

            with zipfile.ZipFile(whl_path, "r") as zf:
                _safe_extract_zip(zf, RUNTIME_DIR)
            try:
                whl_path.unlink()
            except OSError:
                pass

        shutil.rmtree(tmp_dir, ignore_errors=True)
        MARKER_FILE.write_text("ok\n", encoding="utf-8")
        ensure_runtime_on_path()
        mb = runtime_disk_size_mb()
        msg = f"外置推論 runtime 下載完成 ({mb} MB)"
        if on_status:
            on_status(msg)
        return True, msg
    except (urllib.error.URLError, TimeoutError, OSError, zipfile.BadZipFile, RuntimeError) as e:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        if MARKER_FILE.exists():
            try:
                MARKER_FILE.unlink()
            except OSError:
                pass
        msg = f"外置 runtime 下載失敗（Google 雲端不受影響）：{e}"
        if on_status:
            on_status(msg)
        return False, msg
    except Exception as e:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        msg = f"外置 runtime 安裝異常（Google 雲端不受影響）：{e}"
        if on_status:
            on_status(msg)
        return False, msg
    finally:
        _download_lock.release()
