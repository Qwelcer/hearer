from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace


class OpenVinoSession:
    """Adapt an OpenVINO compiled model to GigaAM's ONNX session interface."""

    def __init__(self, compiled):
        self.compiled = compiled
        self.inputs = self.describe(compiled.inputs)
        self.outputs = self.describe(compiled.outputs)

    @staticmethod
    def describe(ports):
        types = {"f32": "float", "f16": "float16", "f64": "double"}
        return [
            SimpleNamespace(
                name=port.get_any_name(),
                type=f"tensor({types.get(port.element_type.get_type_name(), '')})",
            )
            for port in ports
        ]

    def get_inputs(self):
        return self.inputs

    def get_outputs(self):
        return self.outputs

    def run(self, output_names, inputs):
        outputs = self.compiled([inputs[node.name] for node in self.inputs])
        return [outputs[port] for port in self.compiled.outputs]


class OpenVinoTranscriber:
    def __init__(self, model_name, cache, target=None):
        import gigaam
        import openvino as ov
        from gigaam.onnx_utils import load_onnx

        core = ov.Core()
        if target in (None, "GPU"):
            intel_gpus = []
            for name in core.available_devices:
                if name.startswith("GPU"):
                    description = core.get_property(name, "FULL_DEVICE_NAME").lower()
                    if "intel" in description:
                        intel_gpus.append((name, description))
            if not intel_gpus:
                raise RuntimeError("OpenVINO detected no Intel GPU")
            target, _ = min(intel_gpus, key=lambda device: "iris" not in device[1])
        self.device = f"OpenVINO {target} ({core.get_property(target, 'FULL_DEVICE_NAME')})"
        export_root = cache / "onnx"
        export_root.mkdir(parents=True, exist_ok=True)

        def create_session(path):
            return OpenVinoSession(core.compile_model(str(path), target))

        def load(name):
            directory = export_root / name
            if not directory.is_dir():
                with TemporaryDirectory(dir=export_root) as temporary:
                    staging = Path(temporary) / name
                    staging.mkdir()
                    model = gigaam.load_model(
                        name, device="cpu", use_flash=False, download_root=str(cache)
                    )
                    model.to_onnx(str(staging))
                    staging.rename(directory)
            return load_onnx(directory, name, session_factory=create_session)

        self.sessions, self.config = load(model_name)
        self.vad_sessions, self.vad_config = load("vad")

    def transcribe(self, path):
        from gigaam.onnx_utils import infer_onnx
        from gigaam.vad_utils import segment_audio_file

        def vad(audio):
            return infer_onnx(
                [audio], self.vad_config, self.vad_sessions, batch_size=4, progress=False
            )[0]

        chunks, bounds = segment_audio_file(str(path), 16000, vad=vad)
        if not chunks:
            return []
        texts = infer_onnx(
            chunks, self.config, self.sessions, batch_size=4, progress=False
        )
        if isinstance(texts, dict):
            texts = texts["e2e"]
        return [
            {"start": float(start), "end": float(end), "text": text}
            for (start, end), text in zip(bounds, texts, strict=True)
        ]
