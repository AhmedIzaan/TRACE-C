"""Atomic, policy-bound inference checkpoints; failures are recorded but retried."""
import hashlib
import json
import shutil
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path

from .rendering import sha256_file
from .run_region_processing import _atomic_write


class Checkpoints:
    def __init__(self, output: Path, policy: dict, *, resume: Path | None = None, weight_roots=()):
        self.output, self.resume, self.policy = output, resume, policy
        self.weight_roots = tuple(Path(p).resolve() for p in weight_roots)
        self.hash_cache = {}
        self.code = {p.name: sha256_file(p) for p in sorted(Path(__file__).parent.glob("*.py"))}
        self.runtime = {}
        for package in ("PyMuPDF", "paddleocr", "paddlepaddle", "paddlex", "python-doctr", "torch", "torchvision",
                        "numpy", "opencv-python", "opencv-python-headless", "opencv-contrib-python", "opencv-contrib-python-headless"):
            try:
                self.runtime[package] = version(package)
            except PackageNotFoundError:
                self.runtime[package] = None
        executable = shutil.which("tesseract")
        self.runtime["tesseract_executable_sha256"] = sha256_file(Path(executable)) if executable else None

    def binding(self, include_weights=True):
        weights = {}
        for root in self.weight_roots if include_weights else ():
            for path in sorted(root.rglob("*")) if root.is_dir() else ():
                if not path.is_file() or path.suffix.lower() not in {".pt", ".pth", ".pdparams", ".pdiparams", ".json", ".yml", ".yaml", ".traineddata"}:
                    continue
                stat = path.stat()
                key = (str(path), stat.st_size, stat.st_mtime_ns)
                if key not in self.hash_cache:
                    self.hash_cache[key] = sha256_file(path)
                weights[str(path)] = self.hash_cache[key]
        return {"policy": self.policy, "code": self.code, "runtime": self.runtime, "weights": weights}

    def path(self, root, key):
        return root / (hashlib.sha256(key.encode()).hexdigest() + ".json")

    def load(self, key):
        if self.resume is None:
            return None
        path = self.path(self.resume, key)
        if path.is_symlink():
            raise ValueError("Checkpoint cannot be a symlink")
        if not path.is_file():
            return None
        payload = json.loads(path.read_text())
        body = payload["body"]
        if payload["sha256"] != hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest():
            raise ValueError("Checkpoint integrity mismatch")
        if body["key"] != key or json.dumps(body["binding"], sort_keys=True) != json.dumps(self.binding(body["include_weights"]), sort_keys=True):
            raise ValueError("Checkpoint source/settings/code/runtime/model binding changed; use a fresh run")
        if not body["reusable"]:
            return None
        return body["result"]

    def save(self, key, result, *, reusable):
        if self.output.is_symlink():
            raise ValueError("Checkpoint directory cannot be a symlink")
        include_weights = bool(result["primary"]) if "primary" in result else True
        body = {"key": key, "binding": self.binding(include_weights), "include_weights": include_weights,
                "reusable": reusable, "result": result}
        payload = {"body": body, "sha256": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()}
        _atomic_write(self.path(self.output, key), json.dumps(payload, sort_keys=True))
