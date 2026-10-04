"""Lazy docTR 1.1 adapter; preserves real scores and crop-to-page geometry."""
from __future__ import annotations

import hashlib
import importlib
import json
import os
from dataclasses import asdict, dataclass
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from .secondary_backend import SecondaryRegionInput, SecondaryRegionResult
from .rendering import sha256_file


@dataclass(frozen=True)
class DocTRConfig:
    detection_model: str = "db_resnet50"
    recognition_model: str = "crnn_vgg16_bn"
    device: str = "cpu"
    cpu_threads: int = 4
    assume_straight_pages: bool = False

    def __post_init__(self) -> None:
        if not self.detection_model.strip() or not self.recognition_model.strip():
            raise ValueError("docTR model names cannot be empty")
        if self.device not in {"cpu", "cuda", "mps"} or self.cpu_threads <= 0:
            raise ValueError("Invalid docTR device or CPU thread count")

    @property
    def config_id(self) -> str:
        return "doctr-config-" + hashlib.sha256(
            json.dumps(asdict(self), sort_keys=True).encode()
        ).hexdigest()[:20]


class DocTRBackend:
    method = "ocr_doctr"

    def __init__(
        self, config: DocTRConfig | None = None, *, model_cache: Path,
        predictor: Any = None, engine_version: str | None = None,
    ) -> None:
        self.config = config or DocTRConfig()
        self.model_cache = model_cache.resolve()
        self.predictor = predictor
        self.runtime_versions: dict[str, str] = {}
        self.engine_version = engine_version or (
            "test-double" if predictor is not None else "uninitialized"
        )
        self.model_sha256: dict[str, str] = {}

    def _initialize(self) -> None:
        if self.predictor is not None:
            return
        try:
            self.runtime_versions = {
                package: version(package) for package in ("python-doctr", "torch", "torchvision")
            }
        except PackageNotFoundError as error:
            raise RuntimeError(
                "docTR is optional. Install requirements-ocr-secondary.txt; "
                "see the root README for the CPU PyTorch setup."
            ) from error
        self.engine_version = self.runtime_versions["python-doctr"]
        if self.engine_version != "1.1.0":
            raise RuntimeError("This adapter requires the pinned python-doctr==1.1.0 runtime")
        torch = importlib.import_module("torch")
        torch.set_num_threads(self.config.cpu_threads)
        torch.manual_seed(0)
        torch.use_deterministic_algorithms(True)
        os.environ["DOCTR_CACHE_DIR"] = str(self.model_cache)
        # Capture hashes of the actual loaded states, including orientation models.
        # This is independent of docTR's filename-based download cache.
        models = importlib.import_module("doctr.models")
        predictor = models.ocr_predictor(
            det_arch=self.config.detection_model, reco_arch=self.config.recognition_model,
            pretrained=True, assume_straight_pages=self.config.assume_straight_pages,
            preserve_aspect_ratio=True, symmetric_pad=True,
            export_as_straight_boxes=False, detect_orientation=False,
            straighten_pages=False, detect_language=False, detect_layout=False,
            detect_tables=False, det_bs=1, reco_bs=64,
        ).to(self.config.device).eval()
        digest = hashlib.sha256()
        for name, tensor in sorted(predictor.state_dict().items()):
            array = tensor.detach().cpu().contiguous().numpy()
            digest.update(name.encode() + b"\0")
            digest.update(str(array.dtype).encode() + str(array.shape).encode())
            digest.update(array.tobytes())
        self.model_sha256["loaded_state_dict"] = digest.hexdigest()
        self.predictor = predictor

    def process_region(self, request: SecondaryRegionInput) -> SecondaryRegionResult:
        request.validate()
        self._initialize()
        if callable(self.predictor):
            torch = importlib.import_module("torch")
            images = importlib.import_module("doctr.io").DocumentFile.from_images(
                str(request.crop.image_path)
            )
            with torch.inference_mode():
                result = self.predictor(images).export()
        else:
            result = self.predictor.predict(str(request.crop.image_path))
        pages = result.get("pages", [])
        if len(pages) != 1 or tuple(pages[0].get("dimensions", ())) != (
            request.crop.height, request.crop.width
        ):
            raise ValueError("docTR page count or dimensions disagree with the crop")
        tokens, warnings = [], []
        for block_index, block in enumerate(pages[0].get("blocks", [])):
            for line_index, line in enumerate(block.get("lines", [])):
                for word_index, word in enumerate(line.get("words", [])):
                    try:
                        text = word["value"]
                        if not isinstance(text, str) or not text.strip():
                            raise ValueError("docTR word text must be a nonempty string")
                        geometry = word["geometry"]
                        if len(geometry) == 2:
                            (x1, y1), (x2, y2) = geometry
                            if x2 <= x1 or y2 <= y1:
                                raise ValueError("Nonpositive docTR word box")
                            geometry = ((x1, y1), (x2, y1), (x2, y2), (x1, y2))
                        if len(geometry) != 4:
                            raise ValueError("docTR word requires a box or quadrilateral")
                        local = tuple(
                            (float(x) * request.crop.width, float(y) * request.crop.height)
                            for x, y in geometry
                        )
                        orientation = word.get("crop_orientation") or {}
                        tokens.append(request.token(
                            text=text, local_polygon=local,
                            confidence=float(word["confidence"]), engine=self.method,
                            engine_version=self.engine_version,
                            model_name=self.config.detection_model + "+" + self.config.recognition_model,
                            model_version=self.engine_version, occurrence=len(tokens),
                            detection_confidence=(float(word["objectness_score"])
                                if word.get("objectness_score") is not None else None),
                            orientation_degrees=(float(orientation["value"])
                                if orientation.get("value") is not None else None),
                            line_id=f"{request.crop.crop_id}-b{block_index}-l{line_index}",
                        ))
                    except (KeyError, TypeError, ValueError) as error:
                        warnings.append(
                            f"INVALID_DOCTR_WORD:{block_index}:{line_index}:{word_index}:{error}"
                        )
        if not tokens:
            warnings.append("NO_SECONDARY_TEXT")
        return SecondaryRegionResult(tuple(tokens), tuple(warnings))

    def provenance(self) -> dict:
        return {
            "engine": self.method, "engine_version": self.engine_version,
            "config": asdict(self.config), "config_id": self.config.config_id,
            "runtime_versions": self.runtime_versions,
            "model_sha256": self.model_sha256,
            "cached_weight_sha256": {
                path.relative_to(self.model_cache).as_posix(): sha256_file(path)
                for path in sorted(self.model_cache.rglob("*.pt"))
            } if self.model_cache.is_dir() else {},
        }
