"""Atomic, policy-bound inference checkpoints; failures are recorded but retried."""
import hashlib
import json
import os
import shutil
import tempfile
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path

from .rendering import sha256_file


class CheckpointError(ValueError):
    """Persisted inference is corrupt or incompatible; never silently reuse it."""


def _durable_write(path, content):
    """Commit bytes, then the directory entry, before allowing more inference."""
    missing = []
    parent = path.parent
    while not parent.exists():
        missing.append(parent)
        parent = parent.parent
    path.parent.mkdir(parents=True, exist_ok=True)
    for created in reversed(missing):
        directory = os.open(created.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    descriptor, temporary = tempfile.mkstemp(prefix=f'.{path.name}.', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _check_path(path):
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise CheckpointError('Checkpoint path cannot contain a symlink')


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
                if not path.is_file() or path.suffix.lower() not in {".pt", ".pth", ".pdparams", ".pdiparams", ".pdmodel", ".safetensors", ".bin", ".onnx", ".json", ".yml", ".yaml", ".traineddata"}:
                    continue
                stat = path.stat()
                key = (str(path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
                if key not in self.hash_cache:
                    self.hash_cache[key] = sha256_file(path)
                weights[str(path)] = self.hash_cache[key]
        return {"policy": self.policy, "code": self.code, "runtime": self.runtime, "weights": weights}

    def path(self, root, key):
        return root / (hashlib.sha256(key.encode()).hexdigest() + ".json")

    def load(self, key, *, context=None):
        if self.resume is None:
            return None
        path = self.path(self.resume, key)
        _check_path(path)
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text())
            body = payload["body"]
            if not isinstance(payload['sha256'], str):
                raise ValueError('Invalid checkpoint digest')
            if not isinstance(body['reusable'], bool) or not isinstance(body['include_weights'], bool):
                raise ValueError('Invalid checkpoint flags')
            required = ('key', 'binding', 'result')
            if any(k not in body for k in required):
                raise ValueError('Incomplete checkpoint')
        except (ValueError, TypeError, KeyError) as error:
            raise CheckpointError('Checkpoint integrity mismatch: malformed payload') from error
        if payload["sha256"] != hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest():
            raise CheckpointError("Checkpoint integrity mismatch")
        if body["key"] != key or json.dumps(body["binding"], sort_keys=True) != json.dumps(self.binding(body["include_weights"]), sort_keys=True):
            raise CheckpointError("Checkpoint source/settings/code/runtime/model binding changed; use a fresh run")
        if json.dumps(body.get('context'), sort_keys=True) != json.dumps(context, sort_keys=True):
            raise CheckpointError('Checkpoint tile/render/model context binding changed; use a fresh run')
        if context is not None and not body['include_weights']:
            raise CheckpointError('Checkpoint model binding missing')
        if not body["reusable"]:
            return None
        return body["result"]

    def save(self, key, result, *, reusable, context=None):
        _check_path(self.output)
        include_weights = bool(result["primary"]) if "primary" in result else True
        body = {"key": key, "binding": self.binding(include_weights), "include_weights": include_weights,
                "reusable": reusable, "result": result}
        if context is not None:
            body['context'] = context
        payload = {"body": body, "sha256": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()}
        _check_path(self.path(self.output, key))
        try:
            _durable_write(self.path(self.output, key), json.dumps(payload, sort_keys=True))
        except OSError as error:
            raise CheckpointError('Checkpoint durable write failed; inference stopped') from error


class TileCheckpointSession:
    """Use the existing checkpoint store for raw tiles and page progress.

    A journal is validation/coverage metadata, never a shortcut around seam merging.
    Successful empty/partial observations are reusable; failed inference is retried.
    """
    def __init__(self, store, backend, *, render, context, tiles, tile_config,
                 source_path, image_path, selected_boxes_pdf=None):
        from dataclasses import asdict
        if store.resume is not None:
            _check_path(store.output)
            _check_path(store.resume)
            output, previous = store.output.resolve(), store.resume.resolve()
            if output == previous or output in previous.parents or previous in output.parents:
                raise CheckpointError('Tile resume requires a fresh, non-overlapping checkpoint directory')
        if sha256_file(source_path) != render.document_sha256:
            raise CheckpointError('Checkpoint source PDF identity changed')
        if sha256_file(image_path) != render.image_sha256:
            raise CheckpointError('Checkpoint rendered image identity changed')
        self.store, self.backend = store, backend
        self.context = context
        self.key = f'tiled-page:{context.document_name}:{context.page_number}'
        if render.clip_bbox_pdf is not None:
            self.key += ':' + render.render_id
        self.binding = {'schema': 'TRACE_C_TILE_CHECKPOINT_V1',
            'source_sha256': render.document_sha256, 'render': render.to_dict(),
            'context': asdict(context), 'tile_config': asdict(tile_config),
            'tiles': [tile.to_dict() for tile in tiles],
            'selected_boxes_pdf': selected_boxes_pdf,
            'backend': {'engine': backend.method, 'engine_version': backend.engine_version,
                'config': backend.config.to_dict(),
                'runtime_versions': backend.runtime_versions}}
        # Validate previous incomplete/complete page bindings before starting work.
        store.load(self.key, context=self.binding)
        self.completed, self.failed, self.deferred, self.seams = [], [], [], []
        self.total = len(tiles)
        self.record('INCOMPLETE', merge_complete=False)

    def __getattr__(self, name):
        return getattr(self.backend, name)

    def record(self, state, *, merge_complete=False, error=None):
        self.store.save(self.key, {'schema': 'TRACE_C_TILE_PAGE_STATE_V1',
            'state': state, 'tile_count': self.total,
            'completed_tile_ids': list(self.completed), 'failed_tile_ids': list(self.failed),
            'deferred_tile_ids': list(self.deferred), 'completed_seam_ids': list(self.seams),
            'merge_complete': merge_complete, 'error': error}, reusable=True, context=self.binding)

    def defer(self, tile):
        self.deferred.append(tile.tile_id)
        self.record('INCOMPLETE')

    def process_tile(self, image_path, render, context, **geometry):
        from .models import OCRPageResult, OCRPageStatus, OCRToken
        from .artifacts import validate_page_tokens
        if sha256_file(image_path) != geometry['tile_sha256']:
            raise CheckpointError('Checkpoint tile image identity changed')
        # Validate geometry and PNG dimensions even when no inference is required.
        self.backend._validate_tile_inputs(image_path, render, context,
            **{k: v for k, v in geometry.items() if k != 'is_blank'})
        key = self.key + ':' + geometry['tile_id']
        binding = {'page': self.binding, 'geometry': geometry}
        saved = self.store.load(key, context=binding)
        if saved is None:
            result = self.backend.process_tile(image_path, render, context, **geometry)
        else:
            try:
                values = dict(saved)
                values['context'] = context.from_dict(values['context'])
                values['status'] = OCRPageStatus(values['status'])
                values['tokens'] = tuple(OCRToken.from_dict(t) for t in values['tokens'])
                values['warnings'] = tuple(values['warnings'])
                result = OCRPageResult(**values)
                if json.dumps(result.to_dict(), sort_keys=True) != json.dumps(saved, sort_keys=True):
                    raise ValueError('Noncanonical tile result')
                if result.status == OCRPageStatus.FAILED or result.processing_error is not None:
                    raise ValueError('Failed tile marked reusable')
            except (KeyError, TypeError, ValueError, AttributeError) as error:
                raise CheckpointError('Checkpoint tile result invalid') from error
        if result.context != context or result.engine != self.backend.method or result.engine_version != self.backend.engine_version:
            raise CheckpointError('Checkpoint tile result provenance changed')
        try:
            validate_page_tokens(result.tokens, context)
        except ValueError as error:
            raise CheckpointError('Checkpoint tile token provenance or coordinates invalid') from error
        if any(t.tile_id != geometry['tile_id'] for t in result.tokens):
            raise CheckpointError('Checkpoint tile token identity changed')
        if result.tokens and (result.model_name, result.model_version) != (self.backend.config.model_name, self.backend.config.ocr_version):
            raise CheckpointError('Checkpoint tile model provenance changed')
        reusable = result.status != OCRPageStatus.FAILED and result.processing_error is None
        # Commit raw observations before progress or the next inference can run.
        self.store.save(key, result.to_dict(), reusable=reusable, context=binding)
        if reusable:
            (self.seams if geometry['tile_id'].startswith('tile-seam-') else self.completed).append(geometry['tile_id'])
        else:
            self.failed.append(geometry['tile_id'])
        self.record('INCOMPLETE')
        return result

    def finish(self):
        self.record('INCOMPLETE' if self.failed or self.deferred else 'COMPLETE', merge_complete=True)
