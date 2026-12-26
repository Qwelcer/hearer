import argparse
import json
import subprocess
from pathlib import Path
from time import perf_counter

from recognition import Transcriber


def main():
    parser = argparse.ArgumentParser(description="GigaAM-v4 file transcription benchmark")
    parser.add_argument("audio", nargs="+", type=Path)
    parser.add_argument("--model", choices=("v4_rnnt", "v4_ctc"), default="v4_rnnt")
    parser.add_argument("--device", choices=("auto", "cuda", "openvino", "cpu"), default="auto")
    parser.add_argument("--openvino-target", choices=("GPU", "CPU"),
                        help="Override the OpenVINO target for an explicit OpenVINO run")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    for path in args.audio:
        if not path.is_file():
            parser.error(f"File not found: {path}")
    try:
        import torch
        import gigaam  # Check that the model package is installed before starting.
    except ImportError as error:
        parser.error(f"{error}. Install the dependencies described in PROTOTYPE.md.")
    if args.openvino_target and args.device != "openvino":
        parser.error("--openvino-target requires --device openvino")

    started = perf_counter()
    engine = Transcriber(args.model, args.device, args.openvino_target)
    use_cuda = engine.backend == "cuda"
    load_seconds = perf_counter() - started

    files = []
    for path in args.audio:
        duration = float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path.resolve())],
            text=True,
        ).strip())
        if duration <= 0:
            parser.error(f"Invalid audio duration: {path}")
        if use_cuda:
            torch.cuda.reset_peak_memory_stats()
        started = perf_counter()
        segments = engine.transcribe(path)
        if use_cuda:
            torch.cuda.synchronize()
        elapsed = perf_counter() - started
        files.append({
            "audio": str(path),
            "audio_seconds": duration,
            "processing_seconds": round(elapsed, 3),
            "real_time_factor": round(elapsed / duration, 4),
            "peak_allocated_mib": round(torch.cuda.max_memory_allocated() / 2**20, 1)
            if use_cuda else None,
            "text": "\n".join(item["text"] for item in segments),
            "segments": segments,
        })

    report = json.dumps({
        "model": args.model,
        "backend": engine.backend,
        "device": engine.device_name,
        "torch": torch.__version__,
        "cuda": torch.version.cuda,
        "load_seconds": round(load_seconds, 3),
        "files": files,
    }, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
