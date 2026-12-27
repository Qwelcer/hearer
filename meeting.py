import json
import queue
import subprocess
import sys
import threading
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic


CHUNK_SECONDS = 8
TRACK_NAMES = {"microphone": "Я", "system": "Участники"}


def export_clip(source, destination, start, end):
    with wave.open(str(source), "rb") as wav:
        rate = wav.getframerate()
        first_frame = round(start * rate)
        if first_frame >= wav.getnframes():
            return False
        wav.setpos(first_frame)
        data = wav.readframes(round(end * rate) - first_frame)
        if not any(data):
            return False
        with wave.open(str(destination), "wb") as clip:
            clip.setparams(wav.getparams())
            clip.writeframes(data)
    return True


def format_time(seconds):
    hours, remainder = divmod(int(seconds), 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}"


class Meeting:
    def __init__(self, folder, events, system_only=False):
        self.folder = folder
        self.events = events
        self.system_only = system_only
        self.stop = threading.Event()
        self.condition = threading.Condition()
        self.available = 0.
        self.capture_finished = False

    def start(self):
        threading.Thread(target=self.capture, name="WASAPI capture", daemon=True).start()
        threading.Thread(target=self.transcribe, name="GigaAM recognition", daemon=True).start()

    def publish(self, seconds):
        with self.condition:
            self.available = max(self.available, seconds)
            self.condition.notify_all()

    def capture(self):
        try:
            self.folder.mkdir(parents=True, exist_ok=False)
            try:
                self.capture_process(self.system_only)
            except (RuntimeError, TimeoutError) as error:
                if self.system_only or self.available > 0 or self.stop.is_set():
                    raise
                self.events.put((
                    "warning",
                    f"Две дорожки не запустились. Повторяем запись только системного звука. {error}",
                ))
                for name in TRACK_NAMES:
                    track = self.folder / f"{name}.wav"
                    if track.is_file():
                        track.rename(track.with_suffix(".incomplete.wav"))
                self.capture_process(system_only=True)
            summary = json.loads((self.folder / "capture.json").read_text(encoding="utf-8"))
            self.publish(summary["duration_seconds"])
            for name, stats in summary["tracks"].items():
                if not stats["captured_frames"] and not name.startswith("output-"):
                    self.events.put(("warning", f"Нет сигнала с устройства «{stats['device']}»."))
                elif stats["callback_errors_or_overflows"]:
                    self.events.put(("warning", f"Есть пропуски на дорожке «{TRACK_NAMES[name]}»."))
        except Exception as error:
            self.events.put(("warning", f"Ошибка записи. {error}"))
        finally:
            (self.folder / "stop.request").unlink(missing_ok=True)
            (self.folder / "pause.request").unlink(missing_ok=True)
            with self.condition:
                self.capture_finished = True
                self.condition.notify_all()
            self.events.put(("capture_finished", None))

    def capture_process(self, system_only):
        messages = queue.SimpleQueue()
        worker = Path(__file__).with_name("capture_worker.py")
        log_path = self.folder / "capture.log"
        command = [sys.executable, "-X", "utf8", "-u", str(worker), str(self.folder)]
        if system_only:
            command.append("--system-only")

        def read_events(pipe):
            try:
                for line in pipe:
                    messages.put(json.loads(line))
            finally:
                messages.put(("exit", None))

        with log_path.open("a", encoding="utf-8") as log, subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=log,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process:
            reader = threading.Thread(target=read_events, args=(process.stdout,), daemon=True)
            reader.start()
            last_seen = monotonic()
            stop_at = None
            try:
                while True:
                    now = monotonic()
                    if self.stop.is_set() and stop_at is None:
                        (self.folder / "stop.request").touch()
                        stop_at = now
                    if now - last_seen > 15:
                        raise TimeoutError("WASAPI не ответил за 15 секунд. Проверьте устройства Windows.")
                    if stop_at is not None and now - stop_at > 6:
                        raise TimeoutError("WASAPI не завершил запись за 6 секунд.")
                    try:
                        kind, value = messages.get(timeout=.1)
                    except queue.Empty:
                        continue
                    if kind == "exit":
                        break
                    last_seen = monotonic()
                    if kind == "progress":
                        if self.available == 0 and value > 0:
                            self.events.put(("capture_ready", None))
                        self.publish(value)
                    elif kind == "warning":
                        self.events.put((kind, value))
                exit_code = process.wait(timeout=3)
                if exit_code:
                    lines = log_path.read_text(encoding="utf-8", errors="replace").strip().splitlines()
                    detail = f" {lines[-1]}" if lines else ""
                    raise RuntimeError(f"Код процесса записи: {exit_code}.{detail}\nЖурнал: {log_path}")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                reader.join(timeout=1)

    def transcribe(self):
        try:
            with self.condition:
                self.condition.wait_for(lambda: self.available > 0 or self.capture_finished)
                if not self.available:
                    return

            from recognition import Transcriber

            engine = Transcriber()
            self.events.put(("engine", engine.device_name))
            self.process_audio(engine)
        except Exception as error:
            self.events.put(("warning", f"Ошибка распознавания. {error}"))
        finally:
            self.events.put(("recognition_finished", None))

    def process_audio(self, engine):
        with (
            TemporaryDirectory(prefix="hearer-") as directory,
            (self.folder / "transcript.txt").open("w", encoding="utf-8") as transcript,
        ):
            clip = Path(directory) / "clip.wav"
            start = 0.
            while True:
                with self.condition:
                    self.condition.wait_for(
                        lambda: self.available >= start + CHUNK_SECONDS or self.capture_finished
                    )
                    end = min(start + CHUNK_SECONDS, self.available)
                if end <= start:
                    break
                lines = []
                for track, speaker in TRACK_NAMES.items():
                    source = self.folder / f"{track}.wav"
                    if not source.is_file() or not export_clip(source, clip, start, end):
                        continue
                    if end - start < .08:
                        continue
                    for segment in engine.transcribe(clip):
                        text = segment["text"].strip()
                        if text:
                            lines.append((start + segment["start"], speaker, text))
                if lines:
                    block = "".join(
                        f"[{format_time(stamp)}] {speaker} · {text}\n"
                        for stamp, speaker, text in sorted(lines)
                    )
                    transcript.write(block)
                    transcript.flush()
                    self.events.put(("text", block))
                start = end
