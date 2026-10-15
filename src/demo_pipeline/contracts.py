"""Server-owned profiles, model/code bindings and authenticated local artifacts."""
from dataclasses import dataclass,asdict
from pathlib import Path
import hashlib,hmac,os,stat
from importlib.metadata import version,PackageNotFoundError

from src.demo.contracts import DemoError,canonical,digest,load_json,save_json,seal,unseal,checked
from src.ocr.checkpoints import _durable_write
from src.ocr.rendering import sha256_file

STAGES=('SOURCE_VALIDATION','NATIVE_EXTRACTION','OCR_ROUTING','PADDLE_OCR','DOCTR_VERIFICATION',
        'EVIDENCE_EXTRACTION','GEMINI_VISUAL','SEMANTIC_DISCOVERY','RESULT_VALIDATION')


@dataclass(frozen=True)
class Profile:
    version:str='TRACE_C_COMPLETE_SAMPLE_V1'
    diagnostic_ocr:bool=False
    max_pixels:int=4_000_000
    stage_seconds:int=90
    verification_seconds:int=90
    total_seconds:int=240
    memory_mb:int=3072
    virtual_headroom_mb:int=4096
    tiled_threshold_pixels:int=1_500_000
    max_primary_calls:int=16
    max_primary_pixels:int=8_000_000
    paddle_cache:str='outputs/paddlex_cache'
    doctr_cache:str='outputs/doctr_cache'
    def __post_init__(self):
        if (self.version!='TRACE_C_COMPLETE_SAMPLE_V1' or type(self.diagnostic_ocr) is not bool or
            not 1<=self.max_pixels<=4_000_000 or not 1<=self.stage_seconds<=120 or
            not 1<=self.verification_seconds<=120 or not 1<=self.total_seconds<=300 or
            not 1<=self.tiled_threshold_pixels<=4_000_000 or not 1<=self.max_primary_calls<=16 or not 1<=self.max_primary_pixels<=8_000_000 or
            not 256<=self.memory_mb<=3072 or not 512<=self.virtual_headroom_mb<=4096):raise DemoError('INVALID_PIPELINE_PROFILE')


def code_binding():
    root=Path(__file__).resolve().parents[2]
    folders=('src/demo_pipeline','src/ocr','src/evidence','src/structural')
    files=[p for folder in folders for p in (root/folder).rglob('*.py')]
    runtimes={}
    for package in ('PyMuPDF','paddleocr','paddlepaddle','paddlex','python-doctr','torch','torchvision','numpy','opencv-python','opencv-contrib-python'):
        try:runtimes[package]=version(package)
        except PackageNotFoundError:runtimes[package]=None
    return {'code':{str(p.relative_to(root)):sha256_file(p) for p in sorted(files)},'runtime':runtimes}


def model_binding(workspace,profile):
    # Explicit approved cache roots only, never credential/config searches.
    from src.ocr.paddle_backend import PaddleOCRConfig
    config=PaddleOCRConfig();roots={}
    for name in (config.text_detection_model_name,config.text_recognition_model_name,config.textline_orientation_model_name):
        p=Path(profile.paddle_cache)/'official_models'/name
        files=[f.relative_to(workspace) for f in sorted((Path(workspace)/p).rglob('*')) if f.is_file() and '.cache' not in f.parts]
        roots['paddle:'+name]={str(f):sha256_file(checked(workspace,str(f))) for f in files}
    p=Path(profile.doctr_cache)/'models'
    roots['doctr']={str(f):sha256_file(checked(workspace,str(f))) for f in sorted((Path(workspace)/p).glob('*.pt')) for f in [f.relative_to(workspace)]}
    return roots


class AuthenticatedArtifacts:
    """Integrity/authenticity inside a trusted local job store; not evidence verification."""
    def __init__(self,root):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        path=checked(self.root,'artifact.key',exists=False)
        try:
            fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        except FileExistsError:pass
        else:
            with os.fdopen(fd,'wb') as f:f.write(os.urandom(32));f.flush();os.fsync(f.fileno())
        if stat.S_IMODE(path.stat().st_mode)!=0o600 or path.stat().st_size!=32:raise DemoError('INVALID_LOCAL_ARTIFACT_KEY')
        self.key=path.read_bytes()
    def write(self,path,body):
        tag=hmac.new(self.key,canonical(body).encode(),hashlib.sha256).hexdigest()
        save_json(path,{'body':body,'authentication':tag})
    def read(self,path):
        value=load_json(path,32_000_000)
        if set(value)!={'body','authentication'} or not hmac.compare_digest(value['authentication'],hmac.new(self.key,canonical(value['body']).encode(),hashlib.sha256).hexdigest()):raise DemoError('INFERENCE_ARTIFACT_AUTHENTICATION_FAILED')
        return value['body']
