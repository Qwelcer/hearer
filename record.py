import argparse
import json
import math
import queue
import sys
import time
import wave
from tempfile import TemporaryDirectory
from contextlib import ExitStack
from pathlib import Path

import pyaudiowpatch as pa


class Track:
    def __init__(self, path, device, stack):
        self.rate = round(device["defaultSampleRate"])
        self.channels = int(device["maxInputChannels"])
        self.frame_size = self.channels * 2
        self.device = device["name"]
        self.file = stack.enter_context(path.open("wb"))
        self.wav = stack.enter_context(wave.open(self.file, "wb"))
        self.wav.setparams((self.channels, 2, self.rate, 0, "NONE", "not compressed"))
        self.wav.writeframes(b"")
        self.file.flush()
        self.packets = queue.Queue(maxsize=256)
        self.frames = 0
        self.audio_frames = 0
        self.overflows = 0
        self.trimmed_frames = 0
        self.first_packet = None

    def callback(self, data, frames, timing, flags):
        now = time.perf_counter()
        # PortAudio timestamps have a stream-specific origin. Translate the
        # ADC-to-callback interval onto the process-wide monotonic clock.
        delay = timing["current_time"] - timing["input_buffer_adc_time"]
        # PortAudio's WASAPI loopback estimate can lead current_time by one
        # buffer. Both timestamps must still be close to one another.
        if not math.isfinite(delay) or abs(delay) >= 2:
            self.overflows += 1
            return None, pa.paContinue
        if flags & pa.paInputOverflow:
            self.overflows += 1
        try:
            self.packets.put_nowait((now - delay, data))
        except queue.Full:
            self.overflows += 1
        return None, pa.paContinue

    def silence(self, frames):
        while frames > 0:
            count = min(frames, self.rate)
            self.wav.writeframes(b"\0" * (count * self.frame_size))
            self.frames += count
            frames -= count

    def discard(self):
        while True:
            try:
                self.packets.get_nowait()
            except queue.Empty:
                return

    def drain(self, origin, end):
        limit = round((end - origin) * self.rate)
        while True:
            try:
                stamp, data = self.packets.get_nowait()
            except queue.Empty:
                break
            offset = round((stamp - origin) * self.rate)
            count = len(data) // self.frame_size
            if offset >= limit or offset + count <= 0:
                continue
            if self.first_packet is None:
                self.first_packet = stamp - origin
            # Keep adjacent buffers contiguous within 3 ms of callback jitter.
            if self.frames > 0 and abs(offset - self.frames) <= self.rate * .003:
                offset = self.frames
            skip = min(count, max(0, self.frames - offset))
            self.trimmed_frames += skip
            offset += skip
            count = min(count - skip, limit - offset)
            if count <= 0:
                continue
            self.silence(offset - self.frames)
            self.wav.writeframes(data[skip * self.frame_size:(skip + count) * self.frame_size])
            self.frames += count
            self.audio_frames += count


def open_track(audio, device, path, stack):
    index = int(device["index"])
    if not 0 <= index < audio.get_device_count():
        raise OSError("Индекс устройства больше не доступен.")
    channels = int(device["maxInputChannels"])
    if channels < 1:
        raise OSError("Устройство не предоставляет каналов захвата.")
    rates = dict.fromkeys((round(device["defaultSampleRate"]), 48000, 44100))
    formats = ((rate, count) for rate in rates
               for count in dict.fromkeys((channels, min(channels, 2), 1)))

    def callback(*args):
        return track.callback(*args)

    for rate, count in formats:
        try:
            stream = audio.open(
                format=pa.paInt16, channels=count, rate=rate,
                input=True, input_device_index=index, start=False,
                frames_per_buffer=0, stream_callback=callback,
            )
        except OSError as error:
            last_error = error
            continue
        try:
            track = Track(path, dict(device, defaultSampleRate=rate, maxInputChannels=count), stack)
        except Exception:
            stream.close()
            raise
        stack.callback(stream.close)
        return track, stream
    raise OSError(f"{device['name']}: {last_error}") from last_error


class SystemMix:
    rate = 48000

    def __init__(self, path, stack):
        self.file = stack.enter_context(path.open("wb"))
        self.wav = stack.enter_context(wave.open(self.file, "wb"))
        self.wav.setparams((2, 2, self.rate, 0, "NONE", "not compressed"))
        self.wav.writeframes(b"")
        self.frames = 0

    def advance(self, tracks, until):
        import numpy as np

        limit = round(until * self.rate)
        with ExitStack() as stack:
            readers = []
            for track in tracks:
                track.file.flush()
                if track.frames:
                    readers.append(stack.enter_context(wave.open(track.file.name, "rb")))
            while self.frames < limit:
                count = min(self.rate, limit - self.frames)
                mixed = np.zeros((count, 2))
                for reader in readers:
                    positions = np.arange(self.frames, self.frames + count) * (
                        reader.getframerate() / self.rate)
                    start = int(positions[0])
                    if start >= reader.getnframes():
                        continue
                    reader.setpos(start)
                    samples = np.frombuffer(reader.readframes(int(positions[-1]) - start + 2),
                                            dtype="<i2").reshape(-1, reader.getnchannels())
                    for channel in range(2):
                        mixed[:, channel] += np.interp(
                            positions - start, np.arange(len(samples)),
                            samples[:, min(channel, samples.shape[1] - 1)], right=0)
                self.wav.writeframes(mixed.clip(-32768, 32767).astype("<i2").tobytes())
                self.frames += count
        self.file.flush()


def record(audio, sources, output, seconds, *, stop=None, publish=None, prepared=False,
           warn=None, pause=None):
    if not prepared:
        output.mkdir(parents=True, exist_ok=False)
    with ExitStack() as stack:
        mixing = any(label.startswith("output-") for label in sources)
        scratch = Path(stack.enter_context(TemporaryDirectory())) if mixing else output
        mixer = None
        tracks = {}
        streams = {}
        failures = []

        def source_failed(label, error):
            message = f"{sources[label]['name']}: {error}"
            if warn is None:
                raise RuntimeError(message) from error
            failures.append(message)
            warn(f"Дорожка «{label}» недоступна. {message}")

        for label, device in sources.items():
            try:
                tracks[label], streams[label] = open_track(
                    audio, device, (scratch if label.startswith("output-") else output)
                    / f"{label}.wav", stack
                )
            except OSError as error:
                source_failed(label, error)

        origin = time.perf_counter() + .25
        end = origin + seconds
        next_publish = origin + .5
        paused_at = None
        try:
            for label, stream in list(streams.items()):
                try:
                    stream.start_stream()
                except OSError as error:
                    source_failed(label, error)
                    del streams[label]
                    del tracks[label]
            if not streams:
                raise RuntimeError("Не удалось открыть ни одного аудиоустройства. " + " ".join(failures))
            system_tracks = [track for label, track in tracks.items() if label.startswith("output-")]
            if system_tracks:
                mixer = SystemMix(output / "system.wav", stack)
            print(f"Recording to {output}", flush=True)
            while True:
                now = time.perf_counter()
                if pause is not None and pause.is_set() and not (stop and stop.is_set()):
                    if paused_at is None:
                        paused_at = max(origin, now)
                    for track in tracks.values():
                        track.discard()
                    if publish is not None and now >= next_publish:
                        for track in tracks.values():
                            track.file.flush()
                        ready = max(0., paused_at - origin - .35)
                        if mixer is not None:
                            mixer.advance(system_tracks, ready)
                        publish(ready)
                        next_publish = now + .5
                    time.sleep(.02)
                    continue
                if paused_at is not None:
                    origin += now - paused_at
                    end = origin + seconds
                    for track in tracks.values():
                        track.discard()
                    paused_at = None
                if now >= end:
                    break
                if stop is not None and stop.is_set():
                    end = max(origin, now)
                    break
                for label, stream in list(streams.items()):
                    if not stream.is_active():
                        source_failed(label, RuntimeError("Аудиопоток остановился."))
                        del streams[label]
                if not streams:
                    end = min(end, max(origin, now))
                    break
                for track in tracks.values():
                    track.drain(origin, end)
                if publish is not None and now >= next_publish:
                    for track in tracks.values():
                        track.file.flush()
                    ready = max(0., now - origin - .35)
                    if mixer is not None:
                        mixer.advance(system_tracks, ready)
                    publish(ready)
                    next_publish = now + .5
                time.sleep(.02)
        except KeyboardInterrupt:
            end = min(end, max(origin, time.perf_counter()))
        except Exception:
            end = min(end, max(origin, time.perf_counter()))
            raise
        finally:
            end = max(end, origin + max((track.frames / track.rate for track in tracks.values()), default=0))
            for stream in streams.values():
                if stream.is_active():
                    stream.stop_stream()
            for track in tracks.values():
                track.drain(origin, end)
                track.silence(round((end - origin) * track.rate) - track.frames)
            if mixer is not None:
                mixer.advance(system_tracks, end - origin)
    summary = {
        "duration_seconds": end - origin,
        "tracks": {
            label: {
                "device": track.device, "sample_rate": track.rate,
                "channels": track.channels, "frames": track.frames,
                "captured_frames": track.audio_frames,
                "silence_frames": track.frames - track.audio_frames,
                "trimmed_frames": track.trimmed_frames,
                "callback_errors_or_overflows": track.overflows,
                "first_packet_seconds": track.first_packet,
            }
            for label, track in tracks.items()
        },
    }
    report = json.dumps(summary, ensure_ascii=False, indent=2)
    (output / "capture.json").write_text(report + "\n", encoding="utf-8")
    print(report)
    for label, track in tracks.items():
        if not track.audio_frames or track.overflows:
            print(f"Check {label}: no samples or capture errors reported.", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description="Record separate WASAPI inputs")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--mic", type=int, help="WASAPI microphone index")
    parser.add_argument("--loopback", type=int, help="WASAPI loopback input index")
    parser.add_argument("--seconds", type=float, default=120)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with pa.PyAudio() as audio:
        api = audio.get_host_api_info_by_type(pa.paWASAPI)
        devices = {
            info["index"]: info
            for info in (audio.get_device_info_by_index(i) for i in range(audio.get_device_count()))
            if info["hostApi"] == api["index"] and info["maxInputChannels"] > 0
        }
        if args.list:
            for index, info in devices.items():
                kind = "loopback" if info["isLoopbackDevice"] else "microphone"
                print(f"{index}: {kind}: {info['name']}")
            return
        if not args.output or not 0 < args.seconds <= 7200:
            parser.error("--output and a duration between 0 and 7200 seconds are required")
        mic = devices.get(args.mic if args.mic is not None else api["defaultInputDevice"])
        if mic is None or mic["isLoopbackDevice"]:
            parser.error("No WASAPI microphone selected. Use --list to check available inputs.")
        if args.loopback is None:
            loopback = audio.get_default_wasapi_loopback()
        else:
            loopback = devices.get(args.loopback)
        if loopback is None or not loopback["isLoopbackDevice"]:
            parser.error("Select a WASAPI loopback input from --list.")
        record(audio, {"microphone": mic, "system": loopback}, args.output, args.seconds)


if __name__ == "__main__":
    main()
