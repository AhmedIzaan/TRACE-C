"""Versioned role-correct visual entry and a separate exact-consent boundary."""
from dataclasses import dataclass,asdict
from pathlib import Path
import fcntl,json,time

from src.demo.contracts import DemoError,digest,load_json,save_json,seal,unseal,checked
from src.ocr.checkpoints import Checkpoints
from src.structural.visual.contracts import Selection,Config,Mode,Authorization
from src.structural.visual.authorization import CloudAuthorization
from src.structural.visual.requests import authorized,prepare_request,validate_request
from src.structural.visual.run_visual import execute,validated_result
from src.structural.visual.normalized_coordinates import NORMALIZED_VERSION
from src.structural.router import RoutingPolicy,RunBudget
from .admission import validate_side


@dataclass(frozen=True)
class Consent:
    sample_id:str
    role:str
    crop_sha256:str
    expires_at:float
    authorization:object
    config:Config
    def __post_init__(self):
        import math
        if type(self.expires_at) not in (int,float) or not math.isfinite(self.expires_at):raise DemoError('INVALID_CONSENT_EXPIRY')


def register_entry(path,manifest,sample,role,workspace):
    pdf,image,render=validate_side(path,manifest,sample,role,workspace)
    side=sample['sides'][role];source={**side['source'],**side['page']}
    if source['document_type']!=('GEOTECHNICAL' if role=='geotechnical' else 'STRUCTURAL_OR_DRAWING_SET'):raise DemoError('VISUAL_SOURCE_ROLE_INVALID')
    task='TABLE' if side['context']['layout_extent']=='FULL_VECTOR_GRID_VISIBLE' else 'NOTE' if side['context_observations'] else 'ANNOTATION'
    selection=Selection(source,tuple(side['context']['crop_bbox_pdf']),
        'region-'+digest([sample['sample_id'],role,side['png_sha256']])[:24],task,'PREPARED_SAMPLE_SOURCE_BOUND_VISUAL_REVIEW',())
    entry={'schema_version':1,'artifact_type':'TRACE_C_ROLE_VISUAL_SAMPLE_V1','sample_id':sample['sample_id'],
        'role':role,'selection':selection.manifest(),'crop_sha256':side['png_sha256'],'render':side['render'],
        'provider_coordinate_contract':NORMALIZED_VERSION,'engineering_verified':False,'comparison_ready':False}
    return entry,selection,pdf


def preflight(entry,selection,consent):
    if (consent is None or consent.expires_at<=time.time()+consent.config.limits.total_seconds or consent.sample_id!=entry['sample_id'] or
        consent.role!=entry['role'] or consent.crop_sha256!=entry['crop_sha256']):raise DemoError('NOT_AUTHORIZED')
    config=consent.config;auth=consent.authorization
    if config.mode not in (Mode.MOCK,Mode.LIVE) or authorized(selection,config,auth):raise DemoError('NOT_AUTHORIZED')
    if config.mode==Mode.LIVE:
        if not isinstance(auth,CloudAuthorization) or auth.coordinate_contract_version!=NORMALIZED_VERSION or auth.approved_crops.get(selection.manifest()['selection_id'])!=entry['crop_sha256']:
            raise DemoError('NOT_AUTHORIZED')
    if config.limits.per_run!=1 or config.limits.retries!=0:raise DemoError('UNAPPROVED_PILOT_LIMITS')


def run_boundary(path,manifest,sample,role,workspace,output,pilots,*,consent=None,verification_ready=False,mock_provider=None,allow_live=False):
    """Must run outside offline OCR workers; no implicit .env read or network enable."""
    entry,selection,pdf=register_entry(path,manifest,sample,role,workspace)
    try:preflight(entry,selection,consent)
    except DemoError:return {'status':'NOT_AUTHORIZED','reason':'EXACT_CROP_AUTHORIZATION_MISSING_OR_STALE','proposals':[],'cloud_requests':0,'role':role}
    if not verification_ready:return {'status':'DEFERRED','reason':'MANDATORY_VERIFICATION_INCOMPLETE','proposals':[],'cloud_requests':0,'role':role}
    config=consent.config
    if config.mode==Mode.LIVE and not allow_live:return {'status':'NOT_AUTHORIZED','reason':'LIVE_EXECUTION_DISABLED_BY_SERVER','proposals':[],'cloud_requests':0,'role':role}
    output=Path(output);pilots=Path(pilots);output.mkdir(parents=True,exist_ok=False,mode=0o700)
    save_json(output/'entry.json',seal(entry))
    if config.mode==Mode.LIVE:
        # Existing transport and locked durable admissions, never a new client.
        # Credential loading occurs only in this separately launched provider process.
        from src.structural.visual.authorization import load_key
        load_key(workspace)
        summary=execute([selection],output/'provider',pdf=pdf,tokens=[],config=config,
            authorization=consent.authorization,pilot_directory=pilots,verification_ready=True)
        results=[json.loads(line) for line in (output/'provider/visual_proposals.jsonl').read_text().splitlines()]
        requests=[json.loads(line) for line in (output/'provider/visual_requests.jsonl').read_text().splitlines()]
        diagnostics=load_json(output/'provider/visual_diagnostics.json')
        return {'request':requests[0].get('request') if requests else None,'diagnostics':diagnostics,'status':'REVIEW_REQUIRED' if results else 'PROVIDER_ERROR','proposals':results,'summary':summary,'role':role,'execution_kind':'LIVE','cloud_requests':summary['cloud_requests'],'cloud_request_count_kind':'ADMITTED_UPPER_BOUND'}
    # Offline normalised provider fixture: same request, converter and strict validator.
    if mock_provider is None:raise DemoError('MOCK_PROVIDER_MISSING')
    pilots.mkdir(parents=True,exist_ok=True,mode=0o700)
    lockpath=checked(pilots,'mock-admission.lock',exists=False)
    with lockpath.open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        store=Checkpoints(pilots,{'entry':entry,'consent':asdict(consent)},resume=pilots)
        key='mock-admission-'+digest(entry)
        if store.load(key) is not None:raise DemoError('ADMISSION_CONSUMED')
        store.save(key,{'consumed':True},reusable=True)
        budget=RunBudget(RoutingPolicy(max_seconds=config.limits.total_seconds,region_seconds=config.limits.timeout_seconds,max_memory_mb=config.limits.memory_mb))
        request=prepare_request(selection,pdf,[],output/'request',config,consent.authorization,budget)
        if request.manifest['crop_sha256']!=entry['crop_sha256']:raise DemoError('VISUAL_CROP_CHANGED')
        from src.structural.resources import bounded_call
        from src.structural.visual.providers import OfflineFactory
        wrapped,_=bounded_call(OfflineFactory(mock_provider),'interpret',(request,),{'attempt':0,'limits':config.limits},budget)
        if not wrapped['ok']:raise DemoError('MOCK_PROVIDER_'+wrapped['code'])
        reply=wrapped['reply']
        validate_request(request,pdf,config)
        metadata={'usage':{'input_tokens':None,'output_tokens':None,'total_tokens':None,'thinking_tokens':None},
            'elapsed_seconds':0,'provider_status':'RESPONSE_RECEIVED','monetary_cost':None,'http_status':None,
            'finish_reason':'STOP','coordinate_contract_version':NORMALIZED_VERSION}
        result=validated_result(selection,request,reply['raw'],config.limits,metadata)
        result.update(execution_kind='MOCK_ONLY',role=role,document_type=selection.source['document_type'])
        save_json(output/'proposals.json',seal(result))
        return {'status':result['status'],'proposals':result.get('proposals',[]),'role':role,'cloud_requests':0,'execution_kind':'MOCK_ONLY','coordinate_contract':NORMALIZED_VERSION,'usage':result['usage'],'provider_metadata':result['provider_metadata'],'request':request.manifest}


class VisualService:
    """Server-owned consent map; the browser cannot enable or select providers."""
    def __init__(self,consents=None,*,mock_provider=None,allow_live=False,pilot_directory=None):
        self.consents=consents or {};self.mock_provider=mock_provider;self.allow_live=allow_live;self.pilot_directory=Path(pilot_directory).resolve() if pilot_directory else None
        provider_binding=mock_provider.binding() if mock_provider is not None else None
        self.policy_id=digest({'consents':{k:asdict(v) for k,v in self.consents.items()},'mock':provider_binding,'allow_live':allow_live,'pilot_directory':str(self.pilot_directory) if self.pilot_directory else 'WORKSPACE/outputs/demo_pipeline_visual_pilots'})
    def __call__(self,path,manifest,sample,role,workspace,output,pilots,side_result):
        from src.structural.visual.run_visual import verification_complete
        consent=self.consents.get(sample['sample_id'])
        # Shared across jobs, attempts and evaluation roots. Never reset a pilot
        # by selecting a fresh job output directory.
        pilots=self.pilot_directory or Path(workspace)/'outputs/demo_pipeline_visual_pilots'
        ready=verification_complete(side_result['primary_observations'],side_result['reader_comparisons'])
        required=any(s['stage']=='PADDLE_OCR' and s['status']!='SKIPPED_BY_ROUTING' for s in side_result['stages'])
        if required:ready=ready and bool(side_result['primary_observations']) and any(s['stage']=='DOCTR_VERIFICATION' and s['status']=='SUCCEEDED' for s in side_result['stages'])
        if consent is not None and side_result.get('optional_remaining_seconds',consent.config.limits.total_seconds+5)<consent.config.limits.total_seconds+5:
            return {'status':'DEFERRED','reason':'OPTIONAL_PROVIDER_TIME_BUDGET_RESERVED','proposals':[],'role':role,'cloud_requests':0}
        if consent is None or consent.config.mode!=Mode.LIVE:
            return run_boundary(path,manifest,sample,role,workspace,output,pilots,consent=consent,
                verification_ready=ready,mock_provider=self.mock_provider,allow_live=False)
        entry,selection,pdf=register_entry(path,manifest,sample,role,workspace)
        try:preflight(entry,selection,consent)
        except DemoError:return {'status':'NOT_AUTHORIZED','proposals':[],'role':role,'cloud_requests':0}
        if not self.allow_live:return {'status':'NOT_AUTHORIZED','proposals':[],'role':role,'cloud_requests':0}
        if not ready:return {'status':'DEFERRED','reason':'MANDATORY_VERIFICATION_INCOMPLETE','proposals':[],'role':role,'cloud_requests':0}
        # No network restoration inside OCR workers; a separate fixed executable
        # performs the existing authenticated transport after repeating all checks.
        import subprocess,sys,os
        output=Path(output);output.mkdir(parents=True,exist_ok=False,mode=0o700)
        spec={'manifest_path':str(path),'manifest_sha256':manifest['integrity_sha256'],'sample_id':sample['sample_id'],
            'role':role,'workspace':str(workspace),'output':str(output/'execution'),'pilots':str(pilots),'consent':asdict(consent)}
        save_json(output/'spec.json',seal(spec))
        env={k:v for k,v in os.environ.items() if k in {'PATH','LANG','LC_ALL','VIRTUAL_ENV'}}
        proc=subprocess.Popen([sys.executable,'-m','src.demo_pipeline.provider_worker','--spec',str(output/'spec.json')],
            env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        self.active=proc;self.active_job=next((p for p in output.parts if p.startswith('job-')),None)
        try:
            try:proc.wait(timeout=consent.config.limits.total_seconds+5)
            except subprocess.TimeoutExpired:
                from .jobs import Jobs
                Jobs._kill(proc)
            if proc.returncode!=0:return {'status':'PROVIDER_ERROR','proposals':[],'role':role,'cloud_requests':None}
            return unseal(load_json(output/'execution_result.json'))
        finally:self.active=None;self.active_job=None

    def cancel(self,job):
        if getattr(self,'active_job',None)==job and getattr(self,'active',None) is not None:
            from .jobs import Jobs
            Jobs._kill(self.active)
