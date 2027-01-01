# -*- coding: utf-8 -*-
"""Compact GUI installer for VoiceInputLite (zero admin required, instant --onedir launch)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import zipfile

APP_NAME = "VoiceInputLite"
EXE_NAME = "VoiceInputLite.exe"


def _payload_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    p = base / "VoiceInputLite-payload.zip"
    if p.exists():
        return p
    return Path(__file__).resolve().parent / "build" / "VoiceInputLite-payload.zip"


def _default_install_dir() -> str:
    local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return os.path.join(local_app, APP_NAME)


def _create_desktop_shortcut(target_exe: Path, work_dir: Path) -> bool:
    try:
        desktop = Path.home() / "Desktop"
        lnk = desktop / f"{APP_NAME}.lnk"
        ps = (
            f"$s=(New-Object -COM WScript.Shell).CreateShortcut('{str(lnk)}');"
            f"$s.TargetPath='{str(target_exe)}';"
            f"$s.WorkingDirectory='{str(work_dir)}';"
            f"$s.Description='VoiceInputLite 語音輸入';"
            f"$s.Save()"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            check=False,
            timeout=10,
            creationflags=0x08000000 if sys.platform == "win32" else 0,
        )
        return lnk.exists()
    except Exception:
        return False


def _safe_extract(zf: zipfile.ZipFile, dest_dir: Path, on_progress=None) -> None:
    dest_root = dest_dir.resolve()
    infos = zf.infolist()
    total = max(1, len(infos))
    for info in infos:
        name = info.filename
        if name.startswith(("/", "\\")) or ":" in Path(name).drive:
            raise RuntimeError(f"不安全的壓縮路徑：{name}")
        target = (dest_root / name).resolve()
        try:
            target.relative_to(dest_root)
        except ValueError as e:
            raise RuntimeError(f"偵測到路徑穿越：{name}") from e

    for idx, info in enumerate(infos, start=1):
        target = (dest_root / info.filename).resolve()
        if info.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
        if on_progress and (idx % 15 == 0 or idx == total):
            on_progress(idx / total * 100.0)


class InstallerApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("VoiceInputLite 安裝程式")
        self.root.geometry("480x270")
        self.root.resizable(False, False)
        self.root.configure(bg="#0f172a")

        self.dir_var = tk.StringVar(value=_default_install_dir())
        self.shortcut_var = tk.BooleanVar(value=True)
        self.launch_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="免管理員權限，安裝後冷啟動約 0.5 秒。")

        tk.Label(self.root, text="VoiceInputLite v2.0 安裝精靈", bg="#0f172a", fg="#f8fafc", font=("Microsoft JhengHei UI", 13, "bold")).pack(anchor="w", padx=20, pady=(18, 4))
        tk.Label(self.root, text="內建 Google 雲端辨識；離線/備援推論庫於首次需要時自動下載。", bg="#0f172a", fg="#94a3b8", font=("Microsoft JhengHei UI", 8)).pack(anchor="w", padx=20, pady=(0, 14))

        row = tk.Frame(self.root, bg="#0f172a")
        row.pack(fill="x", padx=20)
        tk.Label(row, text="安裝位置：", bg="#0f172a", fg="#e2e8f0", font=("Microsoft JhengHei UI", 9)).pack(side="left")
        tk.Entry(row, textvariable=self.dir_var, width=36, bg="#1e293b", fg="#f8fafc", insertbackground="#ffffff", relief="flat").pack(side="left", padx=6)
        tk.Button(row, text="瀏覽", command=self._browse, bg="#334155", fg="#f8fafc", relief="flat", padx=8).pack(side="left")

        opts = tk.Frame(self.root, bg="#0f172a")
        opts.pack(fill="x", padx=20, pady=(12, 8))
        tk.Checkbutton(opts, text="建立桌面捷徑", variable=self.shortcut_var, bg="#0f172a", fg="#e2e8f0", selectcolor="#1e293b", activebackground="#0f172a", activeforeground="#e2e8f0").pack(side="left")
        tk.Checkbutton(opts, text="安裝後立即啟動", variable=self.launch_var, bg="#0f172a", fg="#e2e8f0", selectcolor="#1e293b", activebackground="#0f172a", activeforeground="#e2e8f0").pack(side="left", padx=18)

        self.pb = ttk.Progressbar(self.root, mode="determinate", maximum=100)
        self.pb.pack(fill="x", padx=20, pady=(6, 4))
        tk.Label(self.root, textvariable=self.status_var, bg="#0f172a", fg="#94a3b8", font=("Microsoft JhengHei UI", 8)).pack(anchor="w", padx=20)

        btns = tk.Frame(self.root, bg="#0f172a")
        btns.pack(fill="x", padx=20, pady=(16, 0))
        self.install_btn = tk.Button(btns, text="開始安裝", command=self._start_install, bg="#0a84ff", fg="#ffffff", font=("Microsoft JhengHei UI", 9, "bold"), relief="flat", padx=18, pady=5, cursor="hand2")
        self.install_btn.pack(side="right")
        tk.Button(btns, text="取消", command=self.root.destroy, bg="#334155", fg="#f8fafc", relief="flat", padx=14, pady=5).pack(side="right", padx=8)

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.dir_var.get())
        if chosen:
            self.dir_var.set(chosen)

    def _start_install(self) -> None:
        payload = _payload_path()
        if not payload.exists():
            messagebox.showerror("安裝錯誤", f"找不到安裝封裝：\n{payload}")
            return
        dest = Path(self.dir_var.get().strip())
        if not str(dest):
            messagebox.showerror("安裝錯誤", "請選擇有效的安裝資料夾。")
            return
        self.install_btn.configure(state="disabled")
        self.status_var.set("正在解壓並安裝...")
        threading.Thread(target=self._install_worker, args=(payload, dest), daemon=True).start()

    def _install_worker(self, payload: Path, dest: Path) -> None:
        try:
            # Close running instance if upgrading in-place
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/F", "/IM", EXE_NAME],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    creationflags=0x08000000,
                )
            dest.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(payload, "r") as zf:
                _safe_extract(zf, dest, on_progress=lambda pct: self.root.after(0, lambda v=pct: self.pb.configure(value=v)))

            exe_path = dest / EXE_NAME
            if self.shortcut_var.get() and exe_path.exists():
                _create_desktop_shortcut(exe_path, dest)

            def _done():
                self.pb.configure(value=100)
                self.status_var.set("安裝完成！")
                if self.launch_var.get() and exe_path.exists():
                    subprocess.Popen([str(exe_path)], cwd=str(dest))
                    self.root.destroy()
                else:
                    messagebox.showinfo("安裝完成", f"已安裝至：\n{dest}\n\n執行檔：{EXE_NAME}")
                    self.root.destroy()

            self.root.after(0, _done)
        except Exception as e:
            self.root.after(0, lambda err=str(e): (
                self.install_btn.configure(state="normal"),
                self.status_var.set(f"安裝失敗：{err}"),
                messagebox.showerror("安裝失敗", err),
            ))

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    InstallerApp().run()
