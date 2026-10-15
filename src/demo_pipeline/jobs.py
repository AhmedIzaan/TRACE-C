"""Extend the existing queue lifecycle; model outputs never replay inference on GET."""
from dataclasses import asdict
from pathlib import Path
import os,subprocess,sys,time

from src.demo.jobs import Jobs as NativeJobs,TERMINAL
from src.demo.contracts import DemoError,checked,load_json,save_json,seal,unseal,digest,identifier
from src.ocr.models import OCRToken
from src.ocr.artifacts import validate_page_tokens
from src.evidence.schema import validate_record
from .contracts import Profile,code_binding,model_binding,AuthenticatedArtifacts,STAGES
from .engine import downstream
from .readers import context,raster_bounds


class Jobs(NativeJobs):
    def __init__(self,registry,root,*,profile=None,visual_service=None,**kwargs):
        self.profile=profile or Profile();self.visual_service=visual_service
        self.artifacts=AuthenticatedArtifacts(root)
        kwargs.setdefault('timeout',min(300,self.profile.total_seconds+15))
        kwargs.setdefault('max_concurrent',1)
        if kwargs['max_concurrent']!=1:raise DemoError('ONE_MODEL_JOB_AT_A_TIME')
        super().__init__(registry,root,**kwargs)

    def submit(self,sample_id,sides=None,semantic=True):
        path,m,s=self.registry.sample(sample_id);sides=sorted(sides or s['sides'])
        if not sides or len(set(sides))!=len(sides) or any(r not in s['sides'] for r in sides):raise DemoError('SIDE_UNAVAILABLE')
        spec={'sample_id':sample_id,'dataset_id':m['dataset_id'],'sides':sides,'manifest_sha256':m['integrity_sha256'],
            'profile':asdict(self.profile),'code_binding':code_binding(),'models':model_binding(self.registry.workspace,self.profile),
            'visual_policy':getattr(self.visual_service,'policy_id','DISABLED_NO_CLOUD_AUTHORIZATION'),'parent_timeout':self.timeout}
        job=identifier('job-',spec)
        with self.lock:
            if self.closed:raise DemoError('JOB_SERVICE_CLOSED')
            if job in self.known:
                state=self.status(job)
                if state['status'] in {'COMPLETED','PARTIAL'}:self.results(job)
                return {**state,'reused':True,'reuse_kind':'VALIDATED_RESULT_REPLAY' if state['status'] in {'COMPLETED','PARTIAL'} else 'EXISTING_JOB'}
            if len(self.pending)+len(self.active)>=self.max_pending:raise DemoError('QUEUE_FULL')
            self._dir(job).mkdir(mode=0o700);save_json(self._dir(job)/'spec.json',seal(spec))
            state={'job_id':job,'sample_id':sample_id,'dataset_id':m['dataset_id'],'status':'QUEUED','stage':'PIPELINE_PLAN',
                'completed_sides':[],'partial_results_available':False,'failure_reason':None,'created_at':time.time(),
                'started_at':None,'finished_at':None,'result_sha256':None,'reused':False,'attempt':1,'planned_stages':{role:list(STAGES) for role in sides}}
            self._save(state);self.known.add(job);self.pending.append(job);self.event.set();return state

    def cancel(self,job):
        state=super().cancel(job)
        if self.visual_service is not None and hasattr(self.visual_service,'cancel'):self.visual_service.cancel(job)
        return state

    def _spec(self,job):
        spec=unseal(load_json(checked(self._dir(job),'spec.json')))
        if spec['parent_timeout']!=self.timeout or identifier('job-',spec)!=job or spec['code_binding']!=code_binding() or spec['models']!=model_binding(self.registry.workspace,self.profile) or spec['profile']!=asdict(self.profile):raise DemoError('JOB_BINDING_CHANGED')
        _,m,s=self.registry.sample(spec['sample_id'])
        if m['integrity_sha256']!=spec['manifest_sha256']:raise DemoError('JOB_SOURCE_CHANGED')
        return spec

    def _attempt(self,job):return self._dir(job)/('attempt-%04d'%self._read(job).get('attempt',1))

    def status(self,job):
        with self.lock:
            if job not in self.known:raise DemoError('UNKNOWN_JOB')
            state=self._read(job);attempt=self._attempt(job);progress=attempt/'progress.json'
            if progress.exists():
                state['stage_progress']=self.artifacts.read(checked(attempt,'progress.json'))['stages']
                if state['status'] in {'FAILED','CANCELLED'}:
                    for rows in state['stage_progress'].values():
                        for stage in rows:
                            if stage['status']=='RUNNING':stage.update(status='INTERRUPTED',safe_reason_code='WORKER_TERMINATED',finished_at=state['finished_at'])
                running=[s['stage'] for rows in state['stage_progress'].values() for s in rows if s['status']=='RUNNING']
                if running and state['status']=='RUNNING':state['stage']=running[-1]
            if (attempt/'partial.json').exists():
                data=self.artifacts.read(checked(attempt,'partial.json'));state['completed_sides']=list(data['sides']);state['partial_results_available']=bool(data['sides'])
            if any((self._dir(job)/'inference'/role/'PADDLE_OCR.json').is_file() for role in ('structural','geotechnical')):state['partial_results_available']=True
            return state

    def resume(self,job):
        with self.lock:
            self._spec(job);state=self.status(job)
            if state['status'] not in {'FAILED','CANCELLED','PARTIAL'}:return state
            if len(self.pending)+len(self.active)>=self.max_pending:raise DemoError('QUEUE_FULL')
            state.update(status='QUEUED',stage='RESUME_PLAN',attempt=state.get('attempt',1)+1,started_at=None,finished_at=None,failure_reason=None)
            self._save(state);self.pending.append(job);self.event.set();return state

    def _execute(self,job):
        proc=None;reason=None;job_started=time.monotonic()
        try:
            spec=self._spec(job);attempt=self._attempt(job);attempt.mkdir(mode=0o700)
            args=[sys.executable,'-m','src.demo_pipeline.worker','--root',str(self.registry.root),'--workspace',str(self.registry.workspace),
                '--spec',str(self._dir(job)/'spec.json'),'--output',str(attempt),'--cache',str(self._dir(job)/'inference')]
            env={k:v for k,v in os.environ.items() if k in {'PATH','LANG','LC_ALL','VIRTUAL_ENV','SYSTEMROOT'}}
            env.update(PYTHONDONTWRITEBYTECODE='1',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1')
            proc=self.launcher(args,cwd=str(Path(__file__).resolve().parents[2]),env=env,stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
            with self.lock:
                self.active[job]=proc
                if self.closed or self._read(job)['status']=='CANCELLED':self._kill(proc);return
            try:proc.wait(timeout=self.timeout)
            except subprocess.TimeoutExpired:self._kill(proc);reason='WORKER_TIMEOUT'
            if proc.returncode not in (0,2):reason=reason or 'WORKER_CRASH'
            if not (attempt/'offline.json').is_file():reason=reason or 'WORKER_INCOMPLETE'
            if not reason:
                result=self.artifacts.read(checked(attempt,'offline.json'))
                if self.visual_service is not None:
                    for role,side in result['sides'].items():
                        try:
                            path,m,s=self.registry.sample(spec['sample_id'])
                            side['optional_remaining_seconds']=max(0,self.profile.total_seconds-(time.monotonic()-job_started))
                            visual=self.visual_service(path,m,s,role,self.registry.workspace,attempt/'visual'/role,self._dir(job)/'visual-admissions',side)
                            side['visual_diagnostics']={k:v for k,v in visual.items() if k!='proposals'}
                            side['visual_proposals']=visual.get('proposals',[]);side['visual_stage_complete']=visual['status'] in {'REVIEW_REQUIRED','UNSUPPORTED'};side['cloud_stage_complete']=side['visual_stage_complete'] and visual.get('execution_kind')=='LIVE'
                            side['unresolved_reasons']=[r for r in side['unresolved_reasons'] if r!='GEMINI_NOT_AUTHORIZED']+([] if side['visual_stage_complete'] else ['GEMINI_'+visual['status']])
                            for stage in side['stages']:
                                if stage['stage']=='GEMINI_VISUAL':stage.update(status=visual['status'],execution_kind=visual.get('execution_kind','SOURCE_AUTHORIZED_PROVIDER'),safe_reason_code=visual.get('reason'))
                            if visual['status']=='PROVIDER_ERROR':side['status']='PARTIAL'
                            if role=='structural' and side['visual_proposals']:
                                chosen=[t for t in side['tokens'] if t['token_id'] in side['authoritative_token_ids']]
                                derived=downstream(chosen,m['sources'][role],self.registry.workspace/m['sources'][role]['source_path'],visual_proposals=side['visual_proposals'],visual_request=visual.get('request'))
                                side['semantic_v2']=derived['semantic_v2'];side['semantic_relationships']=derived['semantic_relationships']
                        except Exception as error:
                            side['status']='PARTIAL'
                            for stage in side['stages']:
                                if stage['stage']=='GEMINI_VISUAL':stage.update(status='FAILED',safe_reason_code=str(error) if isinstance(error,DemoError) and str(error) in {'ADMISSION_CONSUMED','NOT_AUTHORIZED','VISUAL_CROP_CHANGED'} else 'PROVIDER_BOUNDARY_FAILED')
                admissions=[s.get('visual_diagnostics',{}).get('cloud_requests',0) for s in result['sides'].values()]
                result['cloud_requests']=None if any(a is None for a in admissions) else sum(admissions)
                result['cloud_request_count_kind']='ADMITTED_UPPER_BOUND';result['pipeline_profile']=self.profile.version
                self.artifacts.write(attempt/'results.json',result)
                previous=self.artifacts.read(attempt/'progress.json') if (attempt/'progress.json').exists() else {'stages':{}}
                previous['stages'].update({role:side['stages'] for role,side in result['sides'].items()})
                self.artifacts.write(attempt/'progress.json',previous)
        except BaseException:reason='WORKER_OR_INTEGRITY_FAILED'
        finally:
            with self.lock:
                self.active.pop(job,None);state=self._read(job)
                if state['status']=='CANCELLED':return
                if reason:state.update(status='FAILED',stage='FAILED',failure_reason=reason)
                else:
                    try:
                        result=self.artifacts.read(checked(attempt,'results.json'))
                        complete=len(result['sides'])==len(spec['sides']) and all(s['status']=='COMPLETED' for s in result['sides'].values())
                        state.update(status='COMPLETED' if complete else 'PARTIAL' if result['sides'] else 'FAILED',stage='FINISHED',
                            completed_sides=list(result['sides']),partial_results_available=bool(result['sides']),result_sha256=digest(result),
                            failure_reason=None if complete else 'CONFIGURED_OFFLINE_PROCESSING_INCOMPLETE')
                    except Exception:state.update(status='FAILED',stage='FAILED',failure_reason='INVALID_WORKER_RESULT')
                state['finished_at']=time.time();self._save(state)

    @staticmethod
    def _kill(proc):
        # Existing OCR supervision starts separate child sessions. Terminate the
        # whole descendant tree before stopping its supervising worker.
        import signal
        pending=[proc.pid];descendants=[]
        while pending:
            pid=pending.pop();descendants.append(pid)
            try:pending.extend(map(int,Path(f'/proc/{pid}/task/{pid}/children').read_text().split()))
            except OSError:pass
        for pid in reversed(descendants):
            try:
                if os.getpgid(pid)==pid:os.killpg(pid,signal.SIGKILL)
                else:os.kill(pid,signal.SIGKILL)
            except ProcessLookupError:pass
        if proc.poll() is None:proc.wait(timeout=5)

    def results(self,job):
        with self.lock:
            spec=self._spec(job);state=self.status(job);attempt=self._attempt(job)
            final=(attempt/'results.json').is_file() and state['status'] in {'COMPLETED','PARTIAL'}
            if not final and not (attempt/'partial.json').exists():return self.partial_observations(job,spec)
            path=checked(attempt,'results.json' if final else 'partial.json')
            result=self.artifacts.read(path)
            if not result['sides']:return self.partial_observations(job,spec)
            if final and digest(result)!=state['result_sha256']:raise DemoError('RESULT_INTEGRITY')
            manifest_path,m,sample=self.registry.sample(spec['sample_id'])
            for role,side in result['sides'].items():
                if role not in spec['sides'] or side['source']!=m['sources'][role]:raise DemoError('RESULT_SOURCE_MISMATCH')
                raw=sample['sides'][role];tokens=side['tokens']
                if len(tokens)!=len({t['token_id'] for t in tokens}):raise DemoError('RESULT_DUPLICATE_OBSERVATIONS')
                # Authenticate raw inference, then validate contracts and replay only cheap deterministic interpretation.
                from dataclasses import fields
                names={f.name for f in fields(OCRToken)}
                validate_page_tokens(tuple(OCRToken.from_dict({k:v for k,v in t.items() if k in names}) for t in tokens),context(raw))
                chosen=[t for t in tokens if t['token_id'] in side['authoritative_token_ids']]
                semantic_failed=any(stage['stage']=='SEMANTIC_DISCOVERY' and stage['status']=='FAILED' for stage in side['stages'])
                expected=downstream(chosen,m['sources'][role],self.registry.workspace/m['sources'][role]['source_path'],include_semantics=not semantic_failed,visual_proposals=side['visual_proposals'],visual_request=side.get('visual_diagnostics',{}).get('request'))
                for key,value in expected.items():
                    if semantic_failed and key in ('semantic_v2','semantic_relationships'):continue
                    if side[key]!=value:raise DemoError('INVALID_SAVED_EVIDENCE')
                if any(p.get('status')!='REVIEW_REQUIRED' or p.get('evidence_status')!='VISUAL_PROPOSAL_ONLY' for p in side['visual_proposals']):raise DemoError('VISUAL_EVIDENCE_PROMOTION')
            return {**result,'job_id':job,'cached':True,'delivery_kind':'AUTHENTICATED_MODEL_RESULTS_NO_INFERENCE',
                'partial':state['status']!='COMPLETED','engineering_verified':False,'cross_document_matching':False}

    def partial_observations(self,job,spec):
        path,m,s=self.registry.sample(spec['sample_id']);sides={}
        from .readers import region
        from src.demo.contracts import inside
        for role in spec['sides']:
            raw=s['sides'][role]
            policy={'source':raw['source'],'sample_id':s['sample_id'],'crop':raw['render'],'profile':spec['profile'],
                'code':spec['code_binding'],'models':spec['models']}
            observations={}
            for name in ('PADDLE_OCR','DOCTR_VERIFICATION'):
                p=self._dir(job)/'inference'/role/(name+'.json')
                if p.exists():
                    payload=self.artifacts.read(checked(p.parent,p.name))
                    if payload.get('input_binding')!=digest(policy):raise DemoError('INFERENCE_RESULT_CHANGED')
                    tokens=tuple(OCRToken.from_dict(t) for t in payload['tokens']);validate_page_tokens(tokens,context(raw))
                    if any(not inside(t.bbox_pdf,raster_bounds(raw)) or t.region_id!=region(raw).region_id for t in tokens):raise DemoError('PARTIAL_SOURCE_CHANGED')
                    observations[name]=payload
            if observations:sides[role]={'source':raw['source'],'page':raw['page'],'status':'PARTIAL','stage_observations':observations,
                'evidence_v1':[],'semantic_v2':None,'visual_proposals':[],'engineering_verified':False,'comparison_ready':False,
                'evidence_status':'REVIEW_REQUIRED','unresolved_reasons':['PIPELINE_INTERRUPTED_OR_RUNNING','NO_COMPLETED_EVIDENCE_VALIDATION']}
        if not sides:raise DemoError('RESULTS_NOT_READY')
        return {'job_id':job,'sides':sides,'cached':True,'partial':True,'delivery_kind':'AUTHENTICATED_PARTIAL_OBSERVATIONS_NO_INFERENCE',
            'engineering_verified':False,'cross_document_matching':False}
