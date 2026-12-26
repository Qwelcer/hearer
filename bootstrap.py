import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import ttk


APP = Path(__file__).resolve().parent
RUNTIME = Path(sys.executable).with_name("python.exe")
USER_DATA = Path(os.environ["LOCALAPPDATA"]) / "Hearer"
ENVIRONMENT = USER_DATA / "python311"
PYTHON = ENVIRONMENT / "Scripts" / "python.exe"
FFMPEG = ENVIRONMENT / "Scripts" / "ffmpeg.exe"
SETUP_LOG = USER_DATA / "setup.log"
APP_LOG = USER_DATA / "hearer.log"
DEPENDENCIES = USER_DATA / "packages-v1.txt"
GIGAAM_REVISION = "323ca6982c2238f9a7dd728e769dce09e1bcb908"


def application_environment():
    env = os.environ.copy()
    for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        env.pop(key, None)
    env["HEARER_DATA_DIR"] = str(USER_DATA)
    env["PYTHONUTF8"] = "1"
    env["PATH"] = str(FFMPEG.parent) + os.pathsep + env.get("PATH", "")
    return env


def install_dependencies(use_cuda, status):
    USER_DATA.mkdir(parents=True, exist_ok=True)
    DEPENDENCIES.unlink(missing_ok=True)
    env = application_environment()
    with SETUP_LOG.open("w", encoding="utf-8") as log:
        def run(executable, *args):
            subprocess.run(
                [str(executable), *args], env=env, cwd=APP, stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT, check=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

        status("Подготавливаем окружение Python…")
        if not PYTHON.is_file():
            run(RUNTIME, "-m", "venv", str(ENVIRONMENT))
        pip = ("-m", "pip", "--disable-pip-version-check", "--no-input", "install")
        run(PYTHON, *pip, "--upgrade", "pip")
        status("Загружаем PyTorch с CUDA…" if use_cuda else "Загружаем PyTorch…")
        variant = "cu128" if use_cuda else "cpu"
        run(
            PYTHON, *pip, f"torch==2.8.0+{variant}", f"torchaudio==2.8.0+{variant}",
            "--index-url", f"https://download.pytorch.org/whl/{variant}",
            "--extra-index-url", "https://pypi.org/simple",
        )
        status("Устанавливаем GigaAM, OpenVINO и звукозахват…")
        run(
            PYTHON, *pip,
            f"gigaam @ https://github.com/salute-developers/GigaAM/archive/{GIGAAM_REVISION}.zip",
            "openvino==2026.5.1", "PyAudioWPatch==0.2.12.9", "imageio-ffmpeg==0.6.0",
        )
        status("Проверяем, что зависимости запускаются…")
        run(PYTHON, "-c", (
            "import shutil, sys, tkinter, gigaam, openvino, pyaudiowpatch; "
            "from imageio_ffmpeg import get_ffmpeg_exe; "
            "shutil.copy2(get_ffmpeg_exe(), sys.argv[1])"
        ), str(FFMPEG))
        run(FFMPEG, "-version")
    DEPENDENCIES.write_text(variant + "\n", encoding="utf-8")


def launch():
    hidden = subprocess.STARTUPINFO()
    hidden.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    hidden.wShowWindow = subprocess.SW_HIDE
    with APP_LOG.open("a", encoding="utf-8") as log:
        subprocess.Popen(
            [str(PYTHON), "-X", "utf8", str(APP / "hearer.py"), *sys.argv[1:]],
            env=application_environment(), cwd=APP, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT, startupinfo=hidden,
        )


class FirstRun:
    def __init__(self, root):
        self.root = root
        self.messages = queue.SimpleQueue()
        self.working = False
        root.title("Настройка Hearer")
        root.geometry("480x260")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        frame = ttk.Frame(root, padding=22)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Первый запуск Hearer", font=("Segoe UI", 18)).pack(anchor="w")
        ttk.Label(
            frame, text="Зависимости и модель скачиваются при первом использовании.",
            wraplength=420,
        ).pack(anchor="w", pady=(8, 6))
        self.cuda = tk.BooleanVar(value=False)
        self.option = ttk.Checkbutton(frame, variable=self.cuda, text="Установить CUDA для NVIDIA (~3,5 ГБ)")
        self.option.pack(anchor="w")
        self.status = ttk.Label(frame, text="Подключитесь к интернету и начните настройку.", wraplength=420)
        self.status.pack(anchor="w", pady=(10, 4))
        self.progress = ttk.Progressbar(frame, mode="indeterminate")
        self.progress.pack(fill="x", pady=(4, 10))
        self.install = ttk.Button(frame, text="Установить и открыть", command=self.start)
        self.install.pack(side="left")
        ttk.Button(frame, text="Журнал", command=self.open_log).pack(side="right")
        root.after(100, self.poll)

    def open_log(self):
        if SETUP_LOG.exists():
            os.startfile(SETUP_LOG)

    def start(self):
        self.working = True
        self.install.state(["disabled"])
        self.option.state(["disabled"])
        self.progress.start(14)
        use_cuda = self.cuda.get()

        def work():
            try:
                install_dependencies(use_cuda, self.messages.put)
                self.messages.put(None)
            except Exception:
                try:
                    with SETUP_LOG.open("a", encoding="utf-8") as log:
                        traceback.print_exc(file=log)
                except OSError:
                    pass
                self.messages.put("Не удалось установить зависимости. Подробности в журнале.")

        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        while not self.messages.empty():
            message = self.messages.get()
            if message is None:
                try:
                    launch()
                except OSError as error:
                    self.failed(f"Не удалось открыть приложение. {error}")
                else:
                    self.root.destroy()
                    return
            elif message.startswith("Не удалось"):
                self.failed(message)
            else:
                self.status.configure(text=message)
        self.root.after(100, self.poll)

    def failed(self, message):
        self.working = False
        self.progress.stop()
        self.install.state(["!disabled"])
        self.option.state(["!disabled"])
        self.status.configure(text=message)

    def close(self):
        if not self.working:
            self.root.destroy()


if __name__ == "__main__":
    if DEPENDENCIES.is_file() and PYTHON.is_file() and FFMPEG.is_file():
        launch()
    else:
        root = tk.Tk()
        FirstRun(root)
        root.mainloop()
