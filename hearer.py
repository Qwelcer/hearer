import argparse
import os
import queue
import tkinter as tk
import traceback
from datetime import datetime
from time import monotonic
from tkinter import ttk

from data_paths import PROJECT, RESULTS
from meeting import Meeting, format_time


THEMES = {
    "dark": ("#18191c", "#222327", "#1e1f23", "#33343a", "#f2f2f4", "#a3a4ab", "#7a2c96", "#50c4d9"),
    "light": ("#f5f5f7", "#ffffff", "#ffffff", "#dedee5", "#202126", "#62646e", "#ead8f1", "#08778b"),
}
ACCENT = "#cb3001"


class HearerWindow:
    def __init__(self, root, system_only=False):
        self.root = root
        self.system_only = system_only
        self.events = queue.SimpleQueue()
        self.meeting = None
        self.selection = None
        self.capturing = self.recognizing = self.closing = False
        self.started = 0.
        self.warning = ""
        self.has_text = False
        self.history_paths = []
        self.theme_path = RESULTS.parent / "theme.txt"
        try:
            theme = self.theme_path.read_text(encoding="utf-8").strip()
        except OSError:
            theme = "dark"

        root.title("Hearer · системный звук" if system_only else "Hearer")
        root.geometry("1140x720")
        root.minsize(850, 520)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = self.report_callback_exception
        self.style = ttk.Style(root)
        self.style.theme_use("clam")

        header = ttk.Frame(root, padding=(18, 8), style="Panel.TFrame")
        header.pack(fill="x")
        icon_path = PROJECT / "hearer-icon.png"
        if icon_path.is_file():
            self.icon = tk.PhotoImage(file=icon_path)
            root.iconphoto(True, self.icon)
            ttk.Label(header, image=self.icon, style="Panel.TLabel").pack(side="left", padx=(0, 7))
        ttk.Label(header, text="Hearer", style="Panel.TLabel",
                  font=("Segoe UI Semibold", 16)).pack(side="left")
        ttk.Label(header, text="Транскрипция встреч", style="Panel.TLabel").pack(side="left", padx=18)
        for key, label in (("dark", "Тёмная"), ("light", "Светлая")):
            ttk.Button(header, text=label, command=lambda name=key: self.set_theme(name)).pack(
                side="right", padx=(5, 0)
            )

        workspace = ttk.Frame(root)
        workspace.pack(fill="both", expand=True)
        sidebar = ttk.Frame(workspace, width=260, padding=16, style="Panel.TFrame")
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        sidehead = ttk.Frame(sidebar, style="Panel.TFrame")
        sidehead.pack(fill="x", pady=(5, 12))
        ttk.Label(sidehead, text="История встреч", style="Panel.TLabel",
                  font=("Segoe UI Semibold", 15)).pack(side="left")
        self.count = ttk.Label(sidehead, style="Panel.TLabel")
        self.count.pack(side="right")
        self.query = tk.StringVar()
        ttk.Label(sidebar, text="Поиск по встречам", style="Panel.TLabel").pack(anchor="w")
        self.search = ttk.Entry(sidebar, textvariable=self.query)
        self.search.pack(fill="x", pady=(4, 12), ipady=4)
        self.history = tk.Listbox(sidebar, activestyle="none", borderwidth=0,
                                  highlightthickness=0, exportselection=False,
                                  font=("Segoe UI", 11))
        self.history.pack(fill="both", expand=True)
        self.history.bind("<<ListboxSelect>>", self.open_history)
        ttk.Label(sidebar, text="●  Локальное хранение", style="Panel.TLabel").pack(
            anchor="w", pady=(12, 0)
        )
        self.query.trace_add("write", lambda *_: self.render_history())

        content = ttk.Frame(workspace)
        content.pack(side="left", fill="both", expand=True)
        controls = ttk.Frame(content, padding=(20, 14), style="Panel.TFrame")
        controls.pack(fill="x")
        self.status = ttk.Label(controls, text="Готов к записи", wraplength=265,
                                style="Panel.TLabel", font=("Segoe UI Semibold", 11))
        self.timer = ttk.Label(controls, text="00:00:00", style="Panel.TLabel", font=("Consolas", 17))
        self.start_button = ttk.Button(controls, text="●  Начать запись", style="Primary.TButton",
                                       command=self.start_recording)
        self.stop_button = ttk.Button(controls, text="■  Стоп", command=self.stop_recording,
                                      state="disabled")
        self.stop_button.pack(side="right", padx=(7, 0))
        self.start_button.pack(side="right")
        self.timer.pack(side="right", padx=12)
        self.status.pack(side="left", fill="x", expand=True)
        controls.bind("<Configure>", lambda event: self.status.configure(wraplength=max(
            100, event.width - self.stop_button.winfo_reqwidth()
            - self.start_button.winfo_reqwidth() - self.timer.winfo_reqwidth() - 78
        )))

        detail = ttk.Frame(content, padding=(20, 16))
        detail.pack(fill="x")
        self.copy_button = ttk.Button(detail, text="Копировать текст", command=self.copy,
                                      state="disabled")
        self.copy_button.pack(side="right")
        self.title = ttk.Label(detail, text="Новая встреча", font=("Segoe UI Semibold", 22))
        self.title.pack(anchor="w")
        self.device = ttk.Label(detail, text="")
        self.device.pack(anchor="w", pady=(3, 0))

        body = ttk.Frame(content, style="Panel.TFrame", padding=(14, 8))
        body.pack(fill="both", expand=True, padx=20, pady=(0, 15))
        trans_head = ttk.Frame(body, style="Panel.TFrame")
        trans_head.pack(fill="x", pady=(0, 8))
        ttk.Label(trans_head, text="Транскрипция", style="Panel.TLabel",
                  font=("Segoe UI Semibold", 12)).pack(side="left")
        self.word_count = ttk.Label(trans_head, style="Panel.TLabel")
        self.word_count.pack(side="right")
        self.words = 0
        self.text = tk.Text(body, wrap="word", borderwidth=0, padx=10, pady=10,
                            spacing3=9, font=("Segoe UI", 12), state="disabled", undo=False)
        self.text.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=self.text.yview)
        scrollbar.pack(side="right", fill="y")
        self.text.configure(yscrollcommand=scrollbar.set)
        self.text.bind("<Control-a>", self.select_all)

        footer = ttk.Frame(content, padding=(20, 12), style="Panel.TFrame")
        footer.pack(fill="x")
        self.open_button = ttk.Button(footer, text="Открыть в проводнике", command=self.open_folder,
                                      state="disabled")
        self.open_button.pack(side="right")
        ttk.Label(footer, text="Аудиозапись", style="Panel.TLabel",
                  font=("Segoe UI Semibold", 11)).pack(anchor="w")
        self.files = ttk.Label(footer, text="Файлы появятся после начала записи", style="Panel.TLabel")
        self.files.pack(anchor="w")
        self.set_theme(theme if theme in THEMES else "dark", save=False)
        self.set_placeholder("Транскрипция появится здесь после начала записи.")
        self.render_history()
        root.after(100, self.poll)

    def set_theme(self, theme, save=True):
        bg, panel, surface, line, ink, muted, selected, cyan = THEMES[theme]
        self.ink, self.muted = ink, muted
        self.root.configure(bg=bg)
        style = self.style
        style.configure("TFrame", background=bg)
        style.configure("Panel.TFrame", background=panel)
        style.configure("TLabel", background=bg, foreground=ink, font=("Segoe UI", 10))
        style.configure("Panel.TLabel", background=panel, foreground=ink)
        style.configure("TButton", font=("Segoe UI Semibold", 10), padding=(12, 8),
                        background=surface, foreground=ink, bordercolor=line)
        style.map("TButton", background=[("active", selected)], foreground=[("disabled", muted)])
        style.configure("Primary.TButton", background=ACCENT, foreground="white", bordercolor=ACCENT)
        style.map("Primary.TButton", background=[("disabled", surface), ("active", "#df4211")],
                  foreground=[("disabled", muted)])
        style.configure("TEntry", fieldbackground=surface, foreground=ink, bordercolor=line,
                        insertcolor=ink)
        style.configure("Vertical.TScrollbar", background=line, troughcolor=panel, arrowcolor=ink)
        self.history.configure(background=panel, foreground=ink,
                               selectbackground=selected, selectforeground=ink)
        self.text.configure(background=surface, foreground=ink if self.has_text else muted,
                            selectbackground=selected, selectforeground=ink)
        self.text.tag_configure("time", foreground=cyan, font=("Consolas", 10))
        if save:
            try:
                self.theme_path.parent.mkdir(parents=True, exist_ok=True)
                self.theme_path.write_text(theme, encoding="utf-8")
            except OSError:
                self.status.configure(text="Не удалось сохранить тему")

    def render_history(self):
        query = self.query.get().strip().casefold()
        folders = sorted(RESULTS.glob("meeting-*"), reverse=True)
        self.history_paths = []
        self.history.delete(0, "end")
        for folder in folders:
            if not (folder / "capture.json").is_file() and not (folder / "transcript.txt").is_file():
                continue
            title = self.meeting_label(folder)
            if query not in title.casefold():
                try:
                    transcript = (folder / "transcript.txt").read_text(encoding="utf-8")
                except (OSError, UnicodeError):
                    transcript = ""
                if query not in transcript.casefold():
                    continue
            self.history_paths.append(folder)
            self.history.insert("end", title)
            if self.selection == folder:
                self.history.selection_set("end")
        self.count.configure(text=str(len(self.history_paths)))

    @staticmethod
    def meeting_label(folder):
        try:
            stamp = datetime.strptime(folder.name.removeprefix("meeting-"), "%Y%m%d-%H%M%S-%f")
            return stamp.strftime("Встреча · %d.%m.%Y %H:%M")
        except ValueError:
            return folder.name

    def open_history(self, _event):
        indices = self.history.curselection()
        if not indices or self.capturing or self.recognizing:
            return
        self.selection = self.history_paths[indices[0]]
        self.title.configure(text=self.meeting_label(self.selection))
        self.device.configure(text="")
        self.status.configure(text="Готов к записи")
        self.show_files(self.selection)
        self.open_button.configure(state="normal")
        self.has_text = False
        self.words = 0
        self.word_count.configure(text="")
        try:
            text = (self.selection / "transcript.txt").read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            text = ""
        self.set_placeholder("Для этой встречи нет расшифровки.")
        self.copy_button.configure(state="disabled")
        if text.strip():
            self.add_text(text)

    def show_files(self, folder):
        names = [name for name in ("microphone.wav", "system.wav") if (folder / name).is_file()]
        self.files.configure(text="  ·  ".join(names) if names else "Аудиофайлы пока отсутствуют")

    def set_placeholder(self, message):
        self.text.configure(state="normal", foreground=self.muted)
        self.text.delete("1.0", "end")
        self.text.insert("end", message)
        self.text.configure(state="disabled")

    def select_all(self, _event):
        if self.has_text:
            self.text.tag_add("sel", "1.0", "end-1c")
        return "break"

    def start_recording(self):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        folder = RESULTS / f"meeting-{stamp}"
        self.selection = folder
        self.title.configure(text="Новая встреча")
        self.words = 0
        self.word_count.configure(text="")
        self.files.configure(text="Подключаем аудиоустройства…")
        self.history.configure(state="disabled")
        self.search.configure(state="disabled")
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
        logfile = RESULTS / "app-errors.log"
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
        if self.selection is not None and self.selection.is_dir():
            os.startfile(self.selection)

    def add_text(self, block):
        follow = self.text.yview()[1] >= .99
        self.text.configure(state="normal", foreground=self.ink)
        if not self.has_text:
            self.text.delete("1.0", "end")
        for line in block.splitlines(keepends=True):
            if line.startswith("[") and "] " in line:
                stamp, text = line.split("] ", 1)
                self.text.insert("end", stamp + "] ", "time")
                self.text.insert("end", text)
                self.words += len(text.partition(" · ")[2].split() or text.split())
            else:
                self.text.insert("end", line)
                self.words += len(line.split())
        self.word_count.configure(text=f"{self.words} слов")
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
            if self.selection == self.meeting.folder:
                self.show_files(self.selection)
        if not self.capturing and not self.recognizing:
            if self.closing:
                self.root.destroy()
                return
            if self.meeting is not None and self.start_button.instate(["disabled"]):
                self.start_button.configure(state="normal")
                self.history.configure(state="normal")
                self.search.configure(state="normal")
                self.title.configure(text=self.meeting_label(self.meeting.folder))
                self.render_history()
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
