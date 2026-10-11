"""Single-writer, pilot-wide admissions using the existing checkpoint store."""
from contextlib import contextmanager
from dataclasses import asdict
import fcntl
import os
from pathlib import Path

from ...ocr.checkpoints import Checkpoints, _check_path
from ...ocr.rendering import sha256_file
from ..context_schema import identifier
from .gemini import sdk_version, TRANSPORT_VERSION


@contextmanager
def pilot_store(directory, config, authorization):
    root = Path(directory) / identifier('pilot-', {'pilot_id':authorization.pilot_id,
                                                 'source':authorization.document_sha256})
    _check_path(root)
    root.mkdir(parents=True,exist_ok=True)
    lock = root/'writer.lock'; _check_path(lock)
    descriptor = os.open(lock,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(descriptor,fcntl.LOCK_EX|fcntl.LOCK_NB)
        policy = {'type':'TRACE_C_VISUAL_PILOT_V1','authorization':asdict(authorization),
                  'config':asdict(config),'sdk_version':sdk_version(),'transport':TRANSPORT_VERSION,
                  'rules':{p.name:sha256_file(p) for p in sorted(Path(__file__).parent.glob('*.py'))}}
        yield Checkpoints(root,policy,resume=root)
    finally:
        os.close(descriptor)
