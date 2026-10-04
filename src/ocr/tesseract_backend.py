"""Optional Tesseract TSV control with real recognition scores and a timeout."""
from __future__ import annotations

import csv
import io
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from .rendering import sha256_file
from .secondary_backend import SecondaryRegionInput, SecondaryRegionResult


@dataclass(frozen=True)
class TesseractConfig:
    language: str = "eng"
    psm: int = 11
    timeout_seconds: int = 120
    tessdata: str | None = None

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*", self.language):
            raise ValueError("Invalid Tesseract language identifier")
        if self.psm not in range(3, 14) or self.timeout_seconds <= 0:
            raise ValueError("Invalid Tesseract segmentation mode or timeout")


class TesseractRegionBackend:
    method = "ocr_tesseract"

    def __init__(self, config: TesseractConfig | None = None, *, runner=None) -> None:
        self.config = config or TesseractConfig()
        self.runner = runner or subprocess.run
        self.engine_version = "test-double" if runner else "uninitialized"
        self.runtime_versions: dict[str, str] = {}
        self.model_sha256: dict[str, str] = {}
        self.executable_sha256: str | None = None
        self.executable: str | None = "tesseract" if runner else None

    def _initialize(self) -> None:
        if self.executable is not None:
            return
        executable = shutil.which("tesseract")
        if executable is None:
            raise RuntimeError("Install the Tesseract executable and language data to use this control")
        executable_sha256 = sha256_file(Path(executable))
        result = self.runner([executable, "--version"], capture_output=True,
                             text=True, check=True, timeout=10)
        self.engine_version = result.stdout.splitlines()[0].strip()
        self.runtime_versions = {"tesseract": self.engine_version}
        languages = self.runner(
            [executable, "--list-langs"] + (
                ["--tessdata-dir", self.config.tessdata] if self.config.tessdata else []
            ), capture_output=True, text=True, check=True, timeout=10,
        )
        match = re.search(r'"([^"]+)"', languages.stdout)
        if not match:
            raise RuntimeError("Cannot locate Tesseract trained data for model provenance")
        root = Path(match.group(1))
        for language in self.config.language.split("+"):
            model = root / f"{language}.traineddata"
            self.model_sha256[language] = sha256_file(model)
        self.executable_sha256 = executable_sha256
        self.executable = executable

    def process_region(self, request: SecondaryRegionInput) -> SecondaryRegionResult:
        request.validate()
        self._initialize()
        command = [self.executable, str(request.crop.image_path), "stdout",
                   "-l", self.config.language, "--psm", str(self.config.psm),
                   "--dpi", str(request.render.dpi)]
        if self.config.tessdata:
            command.extend(["--tessdata-dir", self.config.tessdata])
        command.append("tsv")
        result = self.runner(command, capture_output=True, text=True, check=True,
                             timeout=self.config.timeout_seconds)
        tokens, warnings = [], []
        for row_index, row in enumerate(csv.DictReader(io.StringIO(result.stdout), delimiter="\t")):
            if row.get("level") != "5" or not (row.get("text") or "").strip():
                continue
            try:
                confidence = float(row["conf"]) / 100
                x, y, width, height = (float(row[key]) for key in ("left", "top", "width", "height"))
                if width <= 0 or height <= 0:
                    raise ValueError("Nonpositive Tesseract word dimensions")
                tokens.append(request.token(
                    text=row["text"].strip(), confidence=confidence,
                    local_polygon=((x, y), (x + width, y), (x + width, y + height), (x, y + height)),
                    engine=self.method, engine_version=self.engine_version,
                    model_name="tesseract-" + self.config.language,
                    model_version=self.engine_version, occurrence=len(tokens),
                    line_id=request.crop.crop_id + ":" + ":".join(
                        row[key] for key in ("block_num", "par_num", "line_num")
                    ),
                ))
            except (KeyError, TypeError, ValueError) as error:
                warnings.append(f"INVALID_TESSERACT_WORD:{row_index}:{error}")
        if not tokens:
            warnings.append("NO_SECONDARY_TEXT")
        return SecondaryRegionResult(tuple(tokens), tuple(warnings))

    def provenance(self) -> dict:
        return {"engine": self.method, "engine_version": self.engine_version,
                "config": asdict(self.config), "runtime_versions": self.runtime_versions,
                "model_sha256": self.model_sha256,
                "executable_sha256": self.executable_sha256}
