import os
import hashlib
import queue
import subprocess
import sys
import threading
import tkinter as tk
import traceback
import re
import time
import urllib.request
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
DESKTOP_DEPENDENCIES = USER_DATA / "desktop-webview-v1.txt"
MODEL_DIR = USER_DATA / ".cache" / "gigaam"
MODEL_FILES = ("v4_rnnt.ckpt", "vad.ckpt", "v4_rnnt_e2e_tokenizer.model",
               "v4_rnnt_raw_tokenizer.model")
CHECKPOINT_HASHES = {"v4_rnnt.ckpt": "af1027b4fa8b306c7aa1974e4b740fe0",
                     "vad.ckpt": "de4f63d34555b07278c7e3022e2b4b7f"}
GIGAAM_REVISION = "323ca6982c2238f9a7dd728e769dce09e1bcb908"


def environment_matches_runtime():
    if not PYTHON.is_file():
        return False
    try:
        config = (ENVIRONMENT / "pyvenv.cfg").read_text(encoding="utf-8")
        for line in config.splitlines():
            key, _, value = line.partition("=")
            if key.strip().lower() == "home":
                home = Path(value.strip().strip('"'))
                return (home / "python.exe").is_file() and home.resolve() == RUNTIME.parent.resolve()
    except (OSError, UnicodeError):
        pass
    return False


def download_update(status, label, count, total, start, initial=0):
    elapsed = time.monotonic() - start
    eta = (total - count) * elapsed / (count - initial) if (
        total and count > initial and elapsed >= 2
    ) else None
    status((label, count, total, eta))


def prepare_models(status):
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name in MODEL_FILES:
        path = MODEL_DIR / name
        if path.is_file() and path.stat().st_size:
            continue
        label = f"Скачиваем {name}"
        status(label)
        partial = path.with_suffix(path.suffix + ".part")
        url = f"https://cdn.chatwm.opensmodel.sberdevices.ru/GigaAM/{name}"
        with urllib.request.urlopen(url, timeout=60) as response, partial.open("wb") as file:
            digest = hashlib.md5(usedforsecurity=False)
            total = int(response.headers.get("Content-Length", 0))
            count = 0
            start = last = time.monotonic()
            while chunk := response.read(256 * 1024):
                file.write(chunk)
                digest.update(chunk)
                count += len(chunk)
                if time.monotonic() - last >= .25 or count == total:
                    download_update(status, label, count, total, start)
                    last = time.monotonic()
        if not count or (total and count != total):
            raise OSError(f"Загрузка {name} не завершилась.")
        if name in CHECKPOINT_HASHES and digest.hexdigest() != CHECKPOINT_HASHES[name]:
            raise OSError(f"Контрольная сумма {name} не совпала.")
        partial.replace(path)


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
    env = application_environment()
    with SETUP_LOG.open("w", encoding="utf-8") as log:
        def run(executable, *args):
            with subprocess.Popen(
                [str(executable), *args], env=env, cwd=APP, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                encoding="utf-8", errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW,
            ) as process:
                label = "Скачиваем пакет"
                total_before = None
                start = time.monotonic()
                initial = 0
                for line in process.stdout:
                    log.write(line)
                    log.flush()
                    line = line.strip()
                    if line.startswith("Downloading "):
                        label = "Скачиваем " + line.split()[1].split(".whl")[0]
                        total_before = None
                    elif line.startswith(("Installing collected packages", "Building wheel")):
                        status("Устанавливаем скачанные пакеты…")
                    elif match := re.fullmatch(r"Progress (\d+) of (\d+)", line):
                        count, total = map(int, match.groups())
                        if total != total_before:
                            total_before, initial, start = total, count, time.monotonic()
                        download_update(status, label, count, total, start, initial)
                if process.wait():
                    raise subprocess.CalledProcessError(process.returncode, process.args)

        status("Подготавливаем окружение Python…")
        if not environment_matches_runtime():
            if PYTHON.is_file():
                status("Восстанавливаем путь к Python после переноса Hearer…")
                run(RUNTIME, "-m", "venv", "--upgrade", str(ENVIRONMENT))
            else:
                DEPENDENCIES.unlink(missing_ok=True)
                run(RUNTIME, "-m", "venv", str(ENVIRONMENT))
        if DEPENDENCIES.is_file() and FFMPEG.is_file():
            try:
                run(PYTHON, "-c", "import gigaam, openvino, pyaudiowpatch")
                if not DESKTOP_DEPENDENCIES.is_file():
                    status("Устанавливаем компоненты окна Hearer…")
                    run(PYTHON, "-m", "pip", "--no-input", "install", "--progress-bar", "raw",
                        "pywebview==5.4")
                    DESKTOP_DEPENDENCIES.write_text("5.4\n", encoding="utf-8")
                return
            except subprocess.CalledProcessError:
                pass
        DEPENDENCIES.unlink(missing_ok=True)
        pip = ("-m", "pip", "--disable-pip-version-check", "--no-input", "install")
        run(PYTHON, *pip, "--upgrade", "pip")
        pip += ("--progress-bar", "raw")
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
            "pywebview==5.4",
        )
        status("Проверяем, что зависимости запускаются…")
        run(PYTHON, "-c", (
            "import shutil, sys, tkinter, gigaam, openvino, pyaudiowpatch; "
            "from imageio_ffmpeg import get_ffmpeg_exe; "
            "shutil.copy2(get_ffmpeg_exe(), sys.argv[1])"
        ), str(FFMPEG))
        run(FFMPEG, "-version")
    DEPENDENCIES.write_text(variant + "\n", encoding="utf-8")
    DESKTOP_DEPENDENCIES.write_text("5.4\n", encoding="utf-8")


def launch():
    hidden = subprocess.STARTUPINFO()
    hidden.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    hidden.wShowWindow = subprocess.SW_HIDE
    with APP_LOG.open("a", encoding="utf-8") as log:
        subprocess.Popen(
            [str(PYTHON), "-X", "utf8", str(APP / "desktop.py"), *sys.argv[1:]],
            env=application_environment(), cwd=APP, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT, startupinfo=hidden,
        )


class FirstRun:
    def __init__(self, root):
        self.root = root
        self.messages = queue.SimpleQueue()
        self.working = False
        root.title("Настройка Hearer")
        root.geometry("500x310")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        frame = ttk.Frame(root, padding=22)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Первый запуск Hearer", font=("Segoe UI", 18)).pack(anchor="w")
        ttk.Label(
            frame, text="Зависимости и модель скачиваются при первом использовании.",
            wraplength=420,
        ).pack(anchor="w", pady=(8, 6))
        try:
            cuda_default = DEPENDENCIES.read_text(encoding="utf-8").strip() == "cu128"
        except OSError:
            cuda_default = False
        self.cuda = tk.BooleanVar(value=cuda_default)
        self.option = ttk.Checkbutton(frame, variable=self.cuda, text="Установить CUDA для NVIDIA (~3,5 ГБ)")
        self.option.pack(anchor="w")
        self.status = ttk.Label(frame, text="Подключитесь к интернету и начните настройку.", wraplength=420)
        self.status.pack(anchor="w", pady=(10, 4))
        self.progress = ttk.Progressbar(frame, mode="determinate", value=0, maximum=100)
        self.progress.pack(fill="x", pady=(4, 10))
        self.details = ttk.Label(frame, text="")
        self.details.pack(anchor="w", pady=(0, 8))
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
        self.progress.configure(value=0)
        use_cuda = self.cuda.get()

        def work():
            try:
                if not dependencies_ready():
                    install_dependencies(use_cuda, self.messages.put)
                prepare_models(self.messages.put)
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
            elif isinstance(message, tuple):
                label, count, total, eta = message
                self.status.configure(text=label)
                if total:
                    self.progress.stop()
                    self.progress.configure(mode="determinate", value=min(100, count / total * 100))
                    remaining = f" · осталось ≈ {max(1, round(eta))} с" if eta is not None else ""
                    self.details.configure(text=f"{count/1e6:.1f} / {total/1e6:.1f} МБ{remaining}")
                else:
                    self.progress.configure(value=0)
                    self.details.configure(text=f"{count/1e6:.1f} МБ · общий размер неизвестен")
            elif message.startswith("Не удалось"):
                self.failed(message)
            else:
                self.status.configure(text=message)
                self.details.configure(text="")
                self.progress.configure(value=0)
        self.root.after(100, self.poll)

    def failed(self, message):
        self.working = False
        self.progress.stop()
        self.progress.configure(value=0)
        self.install.state(["!disabled"])
        self.option.state(["!disabled"])
        self.status.configure(text=message)

    def close(self):
        if not self.working:
            self.root.destroy()


def dependencies_ready():
    return (DEPENDENCIES.is_file() and DESKTOP_DEPENDENCIES.is_file()
            and FFMPEG.is_file() and environment_matches_runtime())


if __name__ == "__main__":
    if dependencies_ready() and all((MODEL_DIR / name).is_file() for name in MODEL_FILES):
        launch()
    else:
        root = tk.Tk()
        FirstRun(root)
        root.mainloop()
