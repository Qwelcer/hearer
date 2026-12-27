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
ENVIRONMENT = USER_DATA / "cuda060"
PYTHON = ENVIRONMENT / "Scripts" / "python.exe"
FFMPEG = RUNTIME.parent / "ffmpeg.exe"
SETUP_LOG = USER_DATA / "setup.log"
APP_LOG = USER_DATA / "hearer.log"
DEPENDENCIES = USER_DATA / "packages-060.txt"
MODEL_DIR = USER_DATA / ".cache" / "gigaam"
MODEL_FILES = ("v4_rnnt.ckpt", "vad.ckpt", "v4_rnnt_e2e_tokenizer.model",
               "v4_rnnt_raw_tokenizer.model")
CHECKPOINT_HASHES = {"v4_rnnt.ckpt": "af1027b4fa8b306c7aa1974e4b740fe0",
                     "vad.ckpt": "de4f63d34555b07278c7e3022e2b4b7f"}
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
    env.pop("HEARER_USE_CUDA", None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["HEARER_DATA_DIR"] = str(USER_DATA)
    env["PYTHONUTF8"] = "1"
    env["PATH"] = str(FFMPEG.parent) + os.pathsep + env.get("PATH", "")
    return env


MODULES = ("numpy", "torch", "torchaudio", "openvino", "pyaudiowpatch", "imageio_ffmpeg",
           "onnx", "onnxruntime", "hydra", "gigaam")


class SetupFailure(RuntimeError):
    pass


def retry(label, action, status, note):
    for attempt in range(1, 4):
        message = f"{label} · попытка {attempt}/3"
        status(message)
        note(message)
        try:
            action(attempt)
        except (OSError, subprocess.CalledProcessError) as error:
            note(f"{label}: {error}")
            if attempt == 3:
                raise SetupFailure(f"Не удалось завершить этап «{label}» за 3 попытки. См. журнал.") from error
            time.sleep(2 ** attempt)
        else:
            note(f"{label}: OK")
            return


def missing_records(packages):
    site = ENVIRONMENT / "Lib" / "site-packages"
    for package in packages:
        name = re.split(r"[ =]", package)[0].lower().replace("-", "_")
        for info in site.glob(f"{name}-*.dist-info"):
            if not (info / "RECORD").is_file():
                yield package
                break


def ensure_group(run, status, note, label, packages, check, indexes=()):
    # A successful pip exit alone does not establish that the module is usable.
    def install(attempt):
        pip = ("-m", "pip", "--isolated", "--disable-pip-version-check", "--no-input",
               "install", "--progress-bar", "raw" if attempt == 1 else "off")
        if attempt > 1:
            pip += ("--no-cache-dir",)
        # pip cannot uninstall a partial wheel without RECORD. Overlay only
        # the affected packages in Hearer's private environment.
        repair = packages if attempt == 3 else tuple(missing_records(packages))
        if repair:
            note(f"Восстановление файлов без удаления: {repair}")
            run(PYTHON, *pip, "--ignore-installed", "--no-deps", *repair, *indexes)
        run(PYTHON, *pip, *packages, *indexes)
        status(f"Проверяем {label}…")
        run(PYTHON, "-c", check)

    retry(label, install, status, note)


def install_dependencies(use_cuda, status):
    USER_DATA.mkdir(parents=True, exist_ok=True)
    env = application_environment()
    if SETUP_LOG.exists() and SETUP_LOG.stat().st_size > 5_000_000:
        SETUP_LOG.replace(SETUP_LOG.with_suffix(".previous.log"))
    with SETUP_LOG.open("a", encoding="utf-8") as log:
        def note(message):
            print(time.strftime("[%Y-%m-%d %H:%M:%S]"), message, file=log, flush=True)

        variant = "cu128" if use_cuda else "cpu"
        note(f"=== Hearer 0.6.0 | Python {sys.version} | {sys.platform} | {variant} ===")
        note(f"app={APP}, data={USER_DATA}, runtime={RUNTIME}")

        def run(executable, *args):
            started = time.monotonic()
            note(subprocess.list2cmdline([str(executable), *args]))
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
                    if not line.startswith("Progress "):
                        note(re.sub(r"(https?://)[^/\s]+@", r"\1***@", line.rstrip()))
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
                code = process.wait()
                note(f"exit={code}, elapsed={time.monotonic() - started:.1f}s")
                if code:
                    raise subprocess.CalledProcessError(process.returncode, process.args)

        DEPENDENCIES.unlink(missing_ok=True)
        status("Проверяем встроенные библиотеки и FFmpeg…")
        run(RUNTIME, "-s", "-c", (
            "import tkinter, " + ", ".join(MODULES) + "; "
            "from openvino import Core; from pyaudiowpatch import PyAudio; "
            "from gigaam import load_model; "
            "print(torch.__version__, torchaudio.__version__); "
            "assert torch.version.cuda is None and torch.__version__ == '2.8.0+cpu'"
        ))
        run(FFMPEG, "-version")
        if use_cuda:
            status("Подготавливаем отдельное окружение CUDA…")
            run(RUNTIME, "-m", "venv", "--system-site-packages", "--without-pip", str(ENVIRONMENT))
            # The CUDA wheels shadow CPU torch only inside this venv.
            ensure_group(run, status, note, "PyTorch для NVIDIA",
                         ("torch==2.8.0+cu128", "torchaudio==2.8.0+cu128"),
                         "import torch, torchaudio, gigaam; print(torch.__version__); "
                         "assert torch.__version__ == torchaudio.__version__ == '2.8.0+cu128'",
                         ("--no-deps", "--index-url", "https://download.pytorch.org/whl/cu128"))
        note("Проверка зависимостей завершена успешно.")
    DEPENDENCIES.write_text(variant + "\n", encoding="utf-8")


def selected_variant():
    try:
        return DEPENDENCIES.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def launch():
    env = application_environment()
    if selected_variant() == "cu128":
        env["HEARER_USE_CUDA"] = "1"
    with APP_LOG.open("a", encoding="utf-8") as log:
        subprocess.Popen(
            [str(APP / "wpf" / "Hearer.exe"), *sys.argv[1:]],
            env=env, cwd=APP, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT,
        )


class FirstRun:
    def __init__(self, root):
        self.root = root
        self.messages = queue.SimpleQueue()
        self.working = False
        root.title("Настройка Hearer")
        root.iconbitmap(str(APP / "Hearer.ico"))
        root.geometry("500x310")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        frame = ttk.Frame(root, padding=22)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Первый запуск Hearer", font=("Segoe UI", 18)).pack(anchor="w")
        ttk.Label(
            frame, text="Библиотеки уже установлены. Интернет нужен для загрузки моделей и необязательной поддержки NVIDIA.",
            wraplength=420,
        ).pack(anchor="w", pady=(8, 6))
        try:
            cuda_default = DEPENDENCIES.read_text(encoding="utf-8").strip() == "cu128"
        except OSError:
            cuda_default = False
        self.cuda = tk.BooleanVar(value=cuda_default)
        self.option = ttk.Checkbutton(frame, variable=self.cuda, text="Установить CUDA для NVIDIA (~3,5 ГБ)")
        self.option.pack(anchor="w")
        self.status = ttk.Label(frame, text="Сохранённые модели будут использованы повторно.", wraplength=420)
        self.status.pack(anchor="w", pady=(10, 4))
        self.progress = ttk.Progressbar(frame, mode="determinate", value=0, maximum=100)
        self.progress.pack(fill="x", pady=(4, 10))
        self.details = ttk.Label(frame, text="")
        self.details.pack(anchor="w", pady=(0, 8))
        self.install = ttk.Button(frame, text="Продолжить", command=self.start)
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
                if not dependencies_ready() or use_cuda != (selected_variant() == "cu128"):
                    install_dependencies(use_cuda, self.messages.put)
                prepare_models(self.messages.put)
                self.messages.put(None)
            except Exception as error:
                try:
                    with SETUP_LOG.open("a", encoding="utf-8") as log:
                        traceback.print_exc(file=log)
                except OSError:
                    pass
                self.messages.put(str(error) if isinstance(error, SetupFailure) else
                                  "Не удалось завершить настройку. Подробности в журнале.")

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
    variant = selected_variant()
    site = RUNTIME.parent / "Lib" / "site-packages"
    if not FFMPEG.is_file() or not all((site / name / "__init__.py").is_file() for name in MODULES):
        return False
    if variant == "cu128":
        cuda = ENVIRONMENT / "Lib" / "site-packages"
        return environment_matches_runtime() and all(
            (cuda / name / "__init__.py").is_file() for name in ("torch", "torchaudio"))
    return variant == "cpu"


if __name__ == "__main__":
    if dependencies_ready() and all((MODEL_DIR / name).is_file() and (MODEL_DIR / name).stat().st_size for name in MODEL_FILES):
        launch()
    else:
        root = tk.Tk()
        FirstRun(root)
        root.mainloop()
