import argparse
import os
import queue
import tkinter as tk
import traceback
from datetime import datetime
from pathlib import Path
from time import monotonic
from tkinter import ttk

from meeting import Meeting, format_time


BACKGROUND = "#f2f5fa"
INK = "#182840"
MUTED = "#53657e"
ACCENT = "#2255cf"


class HearerWindow:
    def __init__(self, root, system_only=False):
        self.root = root
        self.system_only = system_only
        self.events = queue.SimpleQueue()
        self.meeting = None
        self.capturing = self.recognizing = self.closing = False
        self.started = 0.
        self.warning = ""
        self.has_text = False

        root.title("Hearer · системный звук" if system_only else "Hearer")
        root.geometry("850x600")
        root.minsize(630, 400)
        root.configure(bg=BACKGROUND)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = self.report_callback_exception
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TFrame", background=BACKGROUND)
        style.configure("TLabel", background=BACKGROUND, foreground=INK, font=("Segoe UI", 10))
        style.configure("TButton", font=("Segoe UI Semibold", 10), padding=(13, 8))
        style.configure("Primary.TButton", background=ACCENT, foreground="white")
        style.map("Primary.TButton", background=[("disabled", "#dce4f2"), ("active", "#1744b0")],
                  foreground=[("disabled", MUTED)])

        content = ttk.Frame(root, padding=24)
        content.pack(fill="both", expand=True)
        header = ttk.Frame(content)
        header.pack(fill="x")
        ttk.Label(header, text="Hearer", font=("Segoe UI Semibold", 24)).pack(side="left")
        self.timer = ttk.Label(header, text="00:00:00", font=("Consolas", 19))
        self.timer.pack(side="right")

        controls = ttk.Frame(content)
        controls.pack(fill="x", pady=(14, 14))
        self.start_button = ttk.Button(controls, text="●  Запись", style="Primary.TButton",
                                       command=self.start_recording)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(controls, text="■  Остановить", command=self.stop_recording,
                                      state="disabled")
        self.stop_button.pack(side="left", padx=8)
        self.copy_button = ttk.Button(controls, text="Копировать весь текст", command=self.copy,
                                      state="disabled")
        self.copy_button.pack(side="right")

        body = tk.Frame(content, background="white", highlightthickness=1,
                        highlightbackground="#d8e1ef")
        body.pack(fill="both", expand=True)
        self.text = tk.Text(body, wrap="word", borderwidth=0, padx=16, pady=14,
                            spacing3=8, font=("Segoe UI", 12), foreground=INK,
                            state="disabled", undo=False)
        self.text.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=self.text.yview)
        scrollbar.pack(side="right", fill="y")
        self.text.configure(yscrollcommand=scrollbar.set)
        self.text.bind("<Control-a>", self.select_all)
        self.set_placeholder("Транскрипция появится здесь после начала записи.")

        footer = ttk.Frame(content)
        footer.pack(fill="x", pady=(12, 0))
        self.open_button = ttk.Button(footer, text="Открыть папку", command=self.open_folder,
                                      state="disabled")
        self.open_button.pack(side="right")
        self.status = ttk.Label(footer, text="Готов к записи", wraplength=460)
        self.status.pack(side="left", fill="x", expand=True)
        self.device = ttk.Label(content, text="", foreground=MUTED)
        self.device.pack(anchor="w")
        root.after(100, self.poll)

    def set_placeholder(self, message):
        self.text.configure(state="normal", foreground=MUTED)
        self.text.delete("1.0", "end")
        self.text.insert("end", message)
        self.text.configure(state="disabled")

    def select_all(self, _event):
        if self.has_text:
            self.text.tag_add("sel", "1.0", "end-1c")
        return "break"

    def start_recording(self):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        folder = Path(__file__).resolve().parent / "results" / f"meeting-{stamp}"
        self.meeting = Meeting(folder, self.events, system_only=self.system_only)
        self.started = monotonic()
        self.capturing = self.recognizing = True
        self.warning = ""
        self.has_text = False
        self.status.configure(text="Подключаем аудиоустройства Windows…")
        self.device.configure(text="")
        self.set_placeholder("Сохраняем звук. Здесь будут появляться готовые реплики.")
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.copy_button.configure(state="disabled")
        self.open_button.configure(state="disabled")
        self.meeting.start()

    def report_callback_exception(self, exception_type, error, trace):
        logfile = Path(__file__).resolve().parent / "results" / "app-errors.log"
        try:
            logfile.parent.mkdir(parents=True, exist_ok=True)
            with logfile.open("a", encoding="utf-8") as file:
                traceback.print_exception(exception_type, error, trace, file=file)
        except OSError:
            pass
        self.status.configure(text=f"Ошибка интерфейса. {error}")

    def stop_recording(self):
        if self.meeting is not None and self.capturing:
            self.meeting.stop.set()
            self.stop_button.configure(state="disabled")
            self.status.configure(text="Останавливаем запись…")

    def copy(self):
        if self.has_text:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.text.get("1.0", "end-1c").rstrip())
            self.device.configure(text="Текст скопирован")

    def open_folder(self):
        if self.meeting is not None and self.meeting.folder.is_dir():
            os.startfile(self.meeting.folder)

    def add_text(self, block):
        follow = self.text.yview()[1] >= .99
        self.text.configure(state="normal", foreground=INK)
        if not self.has_text:
            self.text.delete("1.0", "end")
        self.text.insert("end", block)
        self.text.configure(state="disabled")
        if follow:
            self.text.see("end")
        self.has_text = True
        self.copy_button.configure(state="normal")

    def poll(self):
        while True:
            try:
                event, value = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "text":
                self.add_text(value)
            elif event == "warning":
                self.warning = value if not self.warning else f"{self.warning}\n{value}"
                self.status.configure(text=self.warning)
            elif event == "engine":
                self.device.configure(text=value)
                if self.capturing and not self.warning:
                    self.status.configure(text="Запись · распознавание активно")
            elif event == "capture_ready":
                if self.capturing and not self.warning:
                    self.status.configure(text="Запись · загрузка модели")
            elif event == "capture_finished":
                self.capturing = False
                self.stop_button.configure(state="disabled")
                if not self.warning and self.recognizing:
                    self.status.configure(text="Запись сохранена · обрабатываем оставшийся звук")
            elif event == "recognition_finished":
                self.recognizing = False

        if self.capturing:
            self.timer.configure(text=format_time(monotonic() - self.started))
        if self.meeting is not None and self.meeting.folder.is_dir():
            self.open_button.configure(state="normal")
        if not self.capturing and not self.recognizing:
            if self.closing:
                self.root.destroy()
                return
            if self.meeting is not None and self.start_button.instate(["disabled"]):
                self.start_button.configure(state="normal")
                self.status.configure(
                    text=self.warning or ("Текст готов" if self.has_text else "Запись завершена")
                )
                if not self.has_text:
                    self.set_placeholder("Транскрипция не появилась. Проверьте запись и статус.")
        self.root.after(100, self.poll)

    def close(self):
        if self.capturing or self.recognizing:
            self.closing = True
            self.stop_recording()
            return
        self.root.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Hearer for Windows")
    parser.add_argument("--system-only", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    HearerWindow(root, system_only=args.system_only)
    root.mainloop()
