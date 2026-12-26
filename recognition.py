import sys
from pathlib import Path


CACHE = Path(__file__).resolve().parent / ".cache" / "gigaam"


class Transcriber:
    def __init__(self, model_name="v4_rnnt", device="auto", openvino_target=None):
        import gigaam
        import torch

        CACHE.mkdir(parents=True, exist_ok=True)
        candidates = ("cuda", "openvino", "cpu") if device == "auto" else (device,)
        for backend in candidates:
            try:
                if backend == "openvino":
                    from openvino_backend import OpenVinoTranscriber

                    self.engine = OpenVinoTranscriber(model_name, CACHE, openvino_target)
                    self.device_name = self.engine.device
                else:
                    if backend == "cuda":
                        if not torch.cuda.is_available():
                            raise RuntimeError(f"CUDA unavailable with PyTorch {torch.__version__}")
                        torch.ones(1, device="cuda")
                    self.model = gigaam.load_model(
                        model_name, device=backend, use_flash=False, download_root=str(CACHE)
                    )
                    self.vad_path = CACHE / "vad.ckpt"
                    if not self.vad_path.is_file():
                        gigaam.load_model("vad", device=backend, download_root=str(CACHE))
                    if backend == "cuda":
                        torch.cuda.synchronize()
                    self.device_name = torch.cuda.get_device_name() if backend == "cuda" else "CPU"
                self.backend = backend
                return
            except Exception as error:
                if backend == candidates[-1]:
                    raise
                if sys.stderr is not None:
                    print(f"{backend}: {error}. Trying the next backend.", file=sys.stderr)

    def transcribe(self, path):
        path = path.resolve()
        if self.backend == "openvino":
            return self.engine.transcribe(path)
        result = self.model.transcribe_longform(
            str(path), vad_model_path=str(self.vad_path), fr_batch_size=4
        )
        formatted = result["e2e"] if isinstance(result, dict) else result
        return [
            {"start": float(item.start), "end": float(item.end), "text": item.text}
            for item in formatted.segments
        ]
