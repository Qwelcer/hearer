import argparse
import contextlib
import json
import sys
from pathlib import Path


class StopFile:
    def __init__(self, path):
        self.path = path

    def is_set(self):
        return self.path.exists()


def main(folder, system_only=False):
    protocol = sys.stdout

    def emit(kind, value):
        print(json.dumps([kind, value], ensure_ascii=True), file=protocol, flush=True)

    stop = StopFile(folder / "stop.request")
    emit("opening", None)
    with contextlib.redirect_stdout(sys.stderr):
        import pyaudiowpatch as pa
        from record import record

        with pa.PyAudio() as audio:
            api = audio.get_host_api_info_by_type(pa.paWASAPI)
            sources = {}
            if not system_only:
                try:
                    if api["defaultInputDevice"] < 0:
                        raise OSError("Windows не видит микрофон.")
                    sources["microphone"] = audio.get_device_info_by_index(api["defaultInputDevice"])
                except OSError as error:
                    emit("warning", f"Микрофон недоступен. {error}")
            outputs = sorted(
                (device for device in audio.get_loopback_device_info_generator()
                 if device["hostApi"] == api["index"]),
                key=lambda device: device["index"],
            )
            for device in outputs:
                sources[f"output-{device['index']}"] = device
            if not outputs:
                emit("warning", "Windows не предоставила устройств захвата системного звука.")
            emit("devices", {name: info["name"] for name, info in sources.items()})
            record(audio, sources, folder, 7200, stop=stop, prepared=True,
                   publish=lambda seconds: emit("progress", seconds),
                   warn=lambda message: emit("warning", message),
                   pause=StopFile(folder / "pause.request"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--system-only", action="store_true")
    args = parser.parse_args()
    main(args.folder, args.system_only)
