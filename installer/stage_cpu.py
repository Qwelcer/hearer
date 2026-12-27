"""Stage only tracked runtime files, never a venv launcher or a user's cache."""
import base64
import hashlib
import json
import re
import shutil
import sys
from importlib.metadata import distributions
from pathlib import Path


def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def stage(site, target):
    lock = Path(__file__).with_name("cpu-requirements.txt").read_text().splitlines()
    packages = {canonical(d.name): d for d in distributions(path=[str(site)])}
    target.mkdir(parents=True, exist_ok=False)
    for requirement in lock:
        name, version = re.split("==| @ ", requirement)
        dist = packages[canonical(name)]
        if name == "gigaam":
            source = json.loads(dist.read_text("direct_url.json"))
            actual = source["url"] + "#" + source["archive_info"]["hash"]
        else:
            actual = dist.version
        if actual != version or not dist.files:
            raise RuntimeError(f"Unexpected or incomplete package: {name} {actual}")
        for item in dist.files:
            if (".." in item.parts or item.is_absolute() or "__pycache__" in item.parts
                    or item.suffix.lower() in {".lib", ".pyc", ".onnx", ".ckpt", ".pt", ".pth.tar"}
                    or str(item).startswith(("torch/include/", "onnx/backend/test/data/"))):
                continue
            src = site / item
            dst = target / item
            if item.hash:
                with src.open("rb") as stream:
                    digest = hashlib.file_digest(stream, item.hash.mode).digest()
                if base64.urlsafe_b64encode(digest).rstrip(b"=").decode() != item.hash.value:
                    raise RuntimeError(f"Wheel hash mismatch: {item}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    print(f"Staged {len(lock)} CPU packages at {target}")


if __name__ == "__main__":
    stage(Path(sys.argv[1]), Path(sys.argv[2]))
