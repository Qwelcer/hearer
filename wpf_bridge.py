"""One UTF-8 JSON request and response per line. EOF asks Meeting to finish."""
import json
import sys
import time

from desktop import DesktopApi


def serve(api, source, output):
    revision = -1
    try:
        for line in source:
            try:
                cmd, arg = json.loads(line)
                if cmd == "record":
                    api.start_stop()
                elif cmd == "pause":
                    api.toggle_pause()
                elif cmd == "open":
                    api.open_folder(arg)
                elif cmd == "folder":
                    api.set_folder(arg)
                elif cmd == "theme":
                    api.theme(arg)
                elif cmd != "poll":
                    raise ValueError("Неизвестная команда")
                result = api.snapshot()
                if revision < 0 or cmd in ("theme", "folder"):
                    settings = api.settings()
                    result.update(theme=settings["theme"], folder=settings["folder"])
                if revision != result["revision"] or cmd == "pause":
                    result["history"] = api.history()
                    revision = result["revision"]
            except Exception as exc:
                result = {"error": str(exc)}
            print(json.dumps(result, ensure_ascii=False), file=output, flush=True)
    finally:
        while not api._can_close():
            time.sleep(.2)


if __name__ == "__main__":
    channel = sys.stdout
    sys.stdout = sys.stderr
    serve(DesktopApi("--system-only" in sys.argv), sys.stdin, channel)
