import argparse
import json
import os
import queue
import re
import threading
from datetime import datetime
from time import monotonic

from data_paths import PROJECT, RESULTS
from meeting import Meeting


LINE = re.compile(r"^\[([\d:]+)\] (?:[^·]* · )?(.*)$")


def segments(text):
    rows = []
    for line in text.splitlines():
        match = LINE.match(line)
        if match:
            value = 0
            for part in match[1].split(":"):
                value = value * 60 + int(part)
            rows.append({"start": value, "text": match[2]})
        elif line.strip():
            rows.append({"start": 0, "text": line})
    return rows


class DesktopApi:
    def __init__(self, system_only=False):
        self._lock = threading.RLock()
        self._events = queue.SimpleQueue()
        self._meeting = None
        self._recording = self._processing = self._stopping = False
        self._started = self._pause_at = self._paused_total = self._duration = 0.
        self._system_only = system_only
        self._text = ""
        self._notice = ""
        self._engine = ""
        self._revision = 0

    def _elapsed(self):
        if not self._recording:
            return self._duration
        return max(0., (self._pause_at or monotonic()) - self._started - self._paused_total)

    def start_stop(self):
        with self._lock:
            if self._recording and not self._stopping:
                self._stopping = True
                self._meeting.stop.set()
            elif not self._processing and not self._recording:
                now = datetime.now()
                folder = RESULTS / now.strftime("meeting-%Y%m%d-%H%M%S-%f")
                self._meeting = Meeting(folder, self._events, system_only=self._system_only)
                self._text = self._notice = self._engine = ""
                self._pause_at = self._paused_total = self._duration = 0.
                self._started = monotonic()
                self._recording = self._processing = True
                self._stopping = False
                self._revision += 1
                self._meeting.start()

    def toggle_pause(self):
        with self._lock:
            if not self._recording or self._stopping or not self._meeting.folder.is_dir():
                return
            flag = self._meeting.folder / "pause.request"
            if self._pause_at:
                flag.unlink(missing_ok=True)
                self._paused_total += monotonic() - self._pause_at
                self._pause_at = 0.
            else:
                flag.touch()
                self._pause_at = monotonic()

    def snapshot(self):
        with self._lock:
            while not self._events.empty():
                kind, value = self._events.get_nowait()
                if kind == "text":
                    self._text += value
                elif kind == "warning":
                    self._notice = value
                elif kind == "engine":
                    self._engine = value
                elif kind == "capture_finished":
                    self._duration = self._elapsed()
                    self._recording = self._stopping = False
                    self._pause_at = 0.
                elif kind == "recognition_finished":
                    self._processing = False
                self._revision += 1
            return {
                "recording": self._recording, "processing": self._processing,
                "stopping": self._stopping, "paused": bool(self._pause_at),
                "duration": int(self._elapsed()), "revision": self._revision,
                "notice": self._notice, "engine": self._engine,
                "current": self._meeting.folder.name if self._meeting else None,
            }

    def history(self):
        with self._lock:
            folders = set(RESULTS.glob("meeting-*"))
            if self._meeting:
                folders.add(self._meeting.folder)
            entries = []
            for folder in sorted(folders, reverse=True):
                current = self._meeting and folder == self._meeting.folder
                active = current and (self._recording or self._processing)
                try:
                    stamp = datetime.strptime(folder.name, "meeting-%Y%m%d-%H%M%S-%f")
                except ValueError:
                    continue
                try:
                    summary = json.loads((folder / "capture.json").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    summary = {}
                try:
                    text = self._text if current else (folder / "transcript.txt").read_text(encoding="utf-8")
                except (OSError, UnicodeError):
                    text = ""
                files = [name for name in ("microphone.wav", "system.wav") if (folder / name).is_file()]
                if not active and not files and not text:
                    continue
                entries.append({
                    "id": folder.name, "title": "Новая встреча" if active else "Встреча",
                    "date": stamp.strftime("%Y-%m-%d"), "time": stamp.strftime("%H:%M"),
                    "duration": int(summary.get("duration_seconds", self._elapsed() if current else 0)),
                    "timeline": segments(text), "files": files,
                    "state": "processing" if active else "ready" if text else "error",
                })
            return entries

    def open_folder(self, key):
        if not isinstance(key, str) or not re.fullmatch(r"meeting-\d{8}-\d{6}-\d{6}", key):
            return
        path = RESULTS / key
        if path.is_dir():
            os.startfile(path)

    def theme(self, value=None):
        path = RESULTS.parent / "theme.txt"
        if value in ("dark", "light"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value, encoding="utf-8")
        try:
            return "light" if path.read_text(encoding="utf-8").strip() == "light" else "dark"
        except OSError:
            return "dark"

    def _can_close(self):
        state = self.snapshot()
        if state["recording"] or state["processing"]:
            self._meeting.stop.set()
            return False
        return True


def main():
    import webview
    parser = argparse.ArgumentParser()
    parser.add_argument("--system-only", action="store_true")
    args = parser.parse_args()
    api = DesktopApi(args.system_only)
    window = webview.create_window(
        "Hearer", str(PROJECT / "desktop_ui" / "index.html"), js_api=api,
        width=1360, height=830, min_size=(620, 640), background_color="#18191c",
    )
    window.events.closing += api._can_close
    webview.start(gui="edgechromium", private_mode=False, http_server=True)


if __name__ == "__main__":
    main()
