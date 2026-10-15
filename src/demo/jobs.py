"""Single-server durable bounded process queue, with cancellation and safe failures."""
from collections import deque
from contextlib import suppress
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

from .contracts import DemoError,checked,load_json,save_json,seal,unseal,digest,code_binding,identifier

TERMINAL={'COMPLETED','PARTIAL','FAILED','CANCELLED'}


class Jobs:
    def __init__(self,registry,root,*,max_concurrent=1,max_pending=4,timeout=90,launcher=None):
        if not 1<=max_concurrent<=2 or not 1<=max_pending<=16 or not 0<timeout<=300:raise DemoError('INVALID_JOB_LIMITS')
        self.registry=registry;self.root=Path(root).absolute();self.timeout=timeout
        if any(p.is_symlink() for p in (self.root,*self.root.parents)):raise DemoError('SYMLINK_PATH')
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.lockfile=open(checked(self.root,'server.lock',exists=False),'a')
        try:fcntl.flock(self.lockfile,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:self.lockfile.close();raise DemoError('JOB_STORE_ALREADY_OPEN') from None
        self.lock=threading.RLock();self.pending=deque();self.active={};self.closed=False
        self.max_pending=max_pending;self.max_concurrent=max_concurrent;self.launcher=launcher or subprocess.Popen
        self.known=set()
        try:
            for p in self.root.glob('job-*/status.json'):
                state=self._read(p.parent.name)
                self.known.add(p.parent.name)
                if state['status'] not in TERMINAL:
                    state.update(status='FAILED',stage='INTERRUPTED',failure_reason='SERVER_RESTART_INTERRUPTED_JOB',finished_at=time.time())
                    self._save(state)
        except BaseException:self.lockfile.close();raise
        self.event=threading.Event()
        self.threads=[threading.Thread(target=self._loop,daemon=True) for _ in range(max_concurrent)]
        for t in self.threads:t.start()

    def _dir(self,job):
        if not isinstance(job,str) or not __import__('re').fullmatch(r'job-[0-9a-f]{24}',job):raise DemoError('UNKNOWN_JOB')
        d=self.root/job
        if d.is_symlink():raise DemoError('SYMLINK_PATH')
        return d

    def _read(self,job):
        value=unseal(load_json(checked(self._dir(job),'status.json')))
        if value['job_id']!=job or value['status'] not in TERMINAL|{'QUEUED','RUNNING'}:raise DemoError('CORRUPT_JOB_STATE')
        return value

    def _save(self,state):save_json(self._dir(state['job_id'])/'status.json',seal(state))

    def submit(self,sample_id,sides,semantic):
        path,m,s=self.registry.sample(sample_id)
        if not sides or len(set(sides))!=len(sides) or any(r not in s['sides'] for r in sides):raise DemoError('SIDE_UNAVAILABLE')
        spec={'sample_id':sample_id,'dataset_id':m['dataset_id'],'sides':sorted(sides),'semantic':semantic,
              'manifest_sha256':m['integrity_sha256'],'code_binding':code_binding(),'execution_limits':{'timeout':self.timeout,'memory_bytes':2147483648,'cpu_seconds':110}}
        job=identifier('job-',spec)
        with self.lock:
            if self.closed:raise DemoError('JOB_SERVICE_CLOSED')
            if job in self.known:
                state=self._read(job)
                if state['status'] in {'COMPLETED','PARTIAL'}:self.results(job)
                return {**state,'reused':True,'reuse_kind':'VALIDATED_RESULT_REPLAY' if state['status'] in {'COMPLETED','PARTIAL'} else 'EXISTING_JOB'}
            if len(self.pending)+len(self.active)>=self.max_pending:raise DemoError('QUEUE_FULL')
            self._dir(job).mkdir(mode=0o700)
            save_json(self._dir(job)/'spec.json',seal(spec))
            state={'job_id':job,'sample_id':sample_id,'dataset_id':m['dataset_id'],'status':'QUEUED','stage':'QUEUED',
                'completed_sides':[],'partial_results_available':False,'failure_reason':None,
                'created_at':time.time(),'started_at':None,'finished_at':None,'result_sha256':None,'reused':False}
            self._save(state);self.known.add(job);self.pending.append(job);self.event.set();return state

    def status(self,job):
        with self.lock:
            if job not in self.known:raise DemoError('UNKNOWN_JOB')
            state=self._read(job)
            if state['status']!='QUEUED':
                partial=self._dir(job)/'partial.json'
                if partial.exists():
                    data=unseal(load_json(checked(self._dir(job),'partial.json')))
                    state['completed_sides']=list(data['sides']);state['partial_results_available']=bool(data['sides'])
            return state

    def results(self,job):
        with self.lock:
            state=self.status(job)
            partial = state['status'] not in {'COMPLETED','PARTIAL'}
            if partial and not (self._dir(job)/'partial.json').is_file():raise DemoError('RESULTS_NOT_READY')
            spec=unseal(load_json(checked(self._dir(job),'spec.json')))
            if identifier('job-',spec)!=job:raise DemoError('JOB_SPEC_INTEGRITY')
            if spec['code_binding']!=code_binding():raise DemoError('JOB_CODE_CHANGED')
            _,m,_=self.registry.sample(spec['sample_id'])
            if m['integrity_sha256']!=spec['manifest_sha256']:raise DemoError('JOB_SOURCE_CHANGED')
            result=unseal(load_json(checked(self._dir(job),'partial.json' if partial else 'results.json'),32_000_000))
            if not partial and digest(result)!=state['result_sha256']:raise DemoError('RESULT_INTEGRITY')
            if partial and not result['sides']:raise DemoError('RESULTS_NOT_READY')
            # Independent deterministic replay; never trust rehashed saved evidence.
            from .extraction import extract_side
            path,m,s=self.registry.sample(spec['sample_id'])
            for role,side in result['sides'].items():
                if role not in spec['sides'] or digest(side)!=digest(extract_side(m,s,role,directory=path.parent,
                        workspace=self.registry.workspace,semantic=spec['semantic'],independent=False)):raise DemoError('INVALID_SAVED_EVIDENCE')
            return {**result,'cached':True,'delivery_kind':'VALIDATED_PARTIAL_RESULT' if partial else 'VALIDATED_SAVED_RESULT','job_id':job,'partial':state['status']!='COMPLETED'}

    def cancel(self,job):
        with self.lock:
            state=self.status(job)
            if state['status'] in TERMINAL:return state
            state.update(status='CANCELLED',stage='CANCELLED',failure_reason='OPERATOR_CANCELLED',finished_at=time.time())
            self._save(state)
            if self.active.get(job) is not None:self._kill(self.active[job])
            return state

    @staticmethod
    def _kill(proc):
        if proc.poll() is None:
            with suppress(ProcessLookupError):os.killpg(proc.pid,signal.SIGKILL)
            proc.wait(timeout=5)

    def _loop(self):
        while True:
            self.event.wait(.2)
            with self.lock:
                if self.closed:return
                if not self.pending:self.event.clear();continue
                job=self.pending.popleft()
                if self._read(job)['status']=='CANCELLED':continue
                state=self._read(job);state.update(status='RUNNING',stage='BOUNDED_NATIVE_EXTRACTION',started_at=time.time());self._save(state)
                # Reserve the slot before launching, so admission limits count this work.
                self.active[job]=None
            self._execute(job)

    def _execute(self,job):
        reason=None;proc=None
        try:
            args=[sys.executable,'-m','apps.api.worker','--root',str(self.registry.root),'--workspace',str(self.registry.workspace),
                  '--spec',str(self._dir(job)/'spec.json'),'--output',str(self._dir(job))]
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
            if not (self._dir(job)/'results.json').is_file():reason=reason or 'WORKER_NO_VALID_RESULT'
        except BaseException:reason='WORKER_FAILED'
        finally:
            with self.lock:
                self.active.pop(job,None);state=self._read(job)
                if state['status']=='CANCELLED':return
                if reason:state.update(status='FAILED',stage='FAILED',failure_reason=reason)
                else:
                    try:
                        result=unseal(load_json(checked(self._dir(job),'results.json'),32_000_000))
                        complete=len(result['sides'])==len(unseal(load_json(self._dir(job)/'spec.json'))['sides']) and all(r['status']=='COMPLETED' for r in result['sides'].values())
                        state.update(status='COMPLETED' if complete else 'PARTIAL' if result['sides'] else 'FAILED',
                            stage='FINISHED',completed_sides=list(result['sides']),partial_results_available=bool(result['sides']),
                            result_sha256=digest(result),failure_reason=None if complete else 'BOUNDED_EXTRACTION_INCOMPLETE')
                    except Exception:state.update(status='FAILED',stage='FAILED',failure_reason='INVALID_WORKER_RESULT')
                state['finished_at']=time.time();self._save(state)

    def close(self):
        with self.lock:
            if self.closed:return
            self.closed=True
            for proc in self.active.values():
                if proc is not None:self._kill(proc)
            self.event.set()
        for t in self.threads:t.join(timeout=6)
        fcntl.flock(self.lockfile,fcntl.LOCK_UN);self.lockfile.close()
