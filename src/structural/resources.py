"""Sequential isolated OCR calls with parent-enforced deadlines and RSS limits.

OCR uses spawn and initializes models in the child, avoiding fork of model
runtimes. Explicit test backends must be serializable and carry test-double provenance.
"""
from dataclasses import dataclass
import multiprocessing as mp
import os
from importlib.metadata import version
from pathlib import Path
import resource
import queue
import threading
import signal
import time

from src.ocr.paddle_backend import PaddleOCRBackend
from .router import BudgetExceeded


def tree_rss(pid):
    pending=[pid]
    total=0
    while pending:
        current=pending.pop()
        total+=rss(current)
        try:
            pending.extend(map(int,Path(f"/proc/{current}/task/{current}/children").read_text().split()))
        except OSError:
            pass
    return total


def rss(pid):
    try:
        values=Path(f'/proc/{pid}/status').read_text().splitlines()
        return next(int(line.split()[1])*1024 for line in values if line.startswith('VmRSS:'))
    except (OSError,StopIteration):
        return 0


@dataclass
class Factory:
    kind: str
    config: object
    cache: Path | None = None

    def __call__(self):
        if self.kind=='profile':
            from .processing import Profiler
            return Profiler(self.config)
        if self.kind=='render':
            return Renderer()
        if self.kind=='topology':
            return Topology()
        if self.kind=='primary':
            return PaddleOCRBackend(self.config)
        from src.ocr.doctr_backend import DocTRBackend
        from src.ocr.tesseract_backend import TesseractRegionBackend
        if self.kind=='doctr':
            return DocTRBackend(self.config,model_cache=self.cache)
        return TesseractRegionBackend(self.config)


class Renderer:
    def render(self,*args,**kwargs):
        from src.ocr.rendering import render_pdf_page, render_pdf_region
        renderer = render_pdf_region if 'clip_bbox_pdf' in kwargs else render_pdf_page
        return renderer(*args,**kwargs)


@dataclass
class InjectedBackend:
    backend: object

    def __call__(self):
        return self.backend


class Topology:
    def probe(self,image,transform,region,**kwargs):
        from dataclasses import asdict
        from src.ocr.ruled_tables import assign_ruled_cells
        _,cells,warnings=assign_ruled_cells(image,(),transform,region,**kwargs)
        return {'cells':[asdict(c) for c in cells],'warnings':list(warnings),
                'associations_verified':False,'ocr_inference':False}

    def process(self,pages,**kwargs):
        from src.ocr.run_region_processing import enrich_ruled_regions
        return enrich_ruled_regions(pages,**kwargs)


def _worker(connection, factory, method, args, kwargs, headroom):
    try:
        os.setsid()  # Parent termination also stops external reader descendants.
        # Bound additional virtual allocation as well as parent-polled resident RAM.
        virtual=int(Path('/proc/self/statm').read_text().split()[0])*resource.getpagesize()
        _,hard=resource.getrlimit(resource.RLIMIT_AS)
        cap=virtual+headroom
        if hard != resource.RLIM_INFINITY:
            cap=min(cap,hard)
        resource.setrlimit(resource.RLIMIT_AS,(cap,hard))
        value=factory()
        result=getattr(value,method)(*args,**kwargs)
        provenance=value.provenance() if hasattr(value,'provenance') else {
            'engine_version':getattr(value,'engine_version',None),'runtime_versions':getattr(value,'runtime_versions',{})}
        connection.send(('OK',result,provenance))
    except BaseException as error:
        try:
            connection.send(('ERROR',type(error).__name__,str(error)))
        except BaseException:
            pass
    finally:
        connection.close()


def bounded_call(factory, method, args, kwargs, budget):
    timeout=min(budget.policy.region_seconds,budget.remaining)
    if timeout<=0:
        raise BudgetExceeded('RUNTIME_BUDGET_EXHAUSTED')
    context=mp.get_context('spawn')
    receive,send=context.Pipe(duplex=False)
    process=context.Process(target=_worker,args=(send,factory,method,args,kwargs,
                           budget.policy.max_memory_mb*1024**2))
    deadline=time.monotonic()+timeout
    process.start()
    send.close()
    message=None
    messages=queue.Queue(maxsize=1)
    def receive_result():
        try:
            messages.put(receive.recv())
        except (EOFError,OSError):
            messages.put(('ERROR','WorkerExit','Result transport ended before completion'))
    reader=threading.Thread(target=receive_result,daemon=True)
    reader.start()
    try:
        while time.monotonic()<deadline:
            used=tree_rss(process.pid)
            budget.peak_worker_rss=max(budget.peak_worker_rss,used)
            if used+rss(os.getpid())>budget.policy.max_memory_mb*1024**2:
                raise BudgetExceeded('MEMORY_BUDGET_EXHAUSTED')
            try:
                message=messages.get(timeout=min(.025,max(0,deadline-time.monotonic())))
                break
            except queue.Empty:
                pass
        if message is None:
            raise BudgetExceeded('REGION_TIMEOUT' if time.monotonic()>=deadline else 'WORKER_FAILED_OR_MEMORY_LIMIT')
        if message[0]!='OK':
            if message[1] in ('KeyboardInterrupt','SystemExit'):
                raise KeyboardInterrupt()
            if message[1]=='MemoryError':
                raise BudgetExceeded('MEMORY_BUDGET_EXHAUSTED')
            raise RuntimeError(f'{message[1]}: {message[2]}')
        return message[1],message[2]
    finally:
        try:
            os.killpg(process.pid,signal.SIGTERM)
        except ProcessLookupError:
            if process.is_alive():
                process.terminate()
        process.join(timeout=1)
        try:
            os.killpg(process.pid,signal.SIGKILL)
        except ProcessLookupError:
            pass
        if process.is_alive():
            process.kill()
            process.join()
        receive.close()
        reader.join(timeout=.05)


class BoundedBackend:
    def __init__(self,factory,budget,*,kind,config=None):
        self.factory,self.budget,self.kind=factory,budget,kind
        self.delegate=None
        if not isinstance(factory,Factory):
            self.delegate=factory()
            if getattr(self.delegate,'engine_version','')!='test-double':
                raise ValueError('Routing injection must be an explicit test-double; production uses spawned adapters')
        if self.delegate is not None:
            import pickle
            self.factory=InjectedBackend(self.delegate)
            pickle.dumps(self.factory)  # Refuse unsafe fork of model runtimes.
        self.config=(config or factory.config) if self.delegate is None else self.delegate.config if kind=='primary' else config
        self.method='ocr_paddleocr' if kind=='primary' else ('ocr_doctr' if factory.kind=='doctr' else 'ocr_tesseract') if isinstance(factory,Factory) else self.delegate.method
        self.engine_version=version('paddleocr') if self.delegate is None and kind=='primary' else getattr(self.delegate,'engine_version','uninitialized')
        self.runtime_versions={p:version(p) for p in ('paddleocr','paddlepaddle','paddlex')} if self.delegate is None and kind=='primary' else getattr(self.delegate,'runtime_versions',{})
        self.observed_provenance={}
        self.attempts=[]

    def _validate_tile_inputs(self,*args,**kwargs):
        return PaddleOCRBackend._validate_tile_inputs(self,*args,**kwargs)

    def process_tile(self,image,render,context,**geometry):
        self.budget.reserve(geometry['width']*geometry['height'])
        start=time.monotonic()
        try:
            result,provenance=bounded_call(self.factory,'process_tile',(image,render,context),geometry,
                self.budget)
            self.observed_provenance=provenance
            self.engine_version=provenance.get('engine_version',self.engine_version)
            self.runtime_versions=provenance.get('runtime_versions',self.runtime_versions)
            return result
        finally:
            self.attempts.append({'method':'PRIMARY_OCR','tile_id':geometry['tile_id'],
                                  'duration_seconds':time.monotonic()-start})

    def process_region(self,request):
        self.budget.reserve(request.crop.width*request.crop.height)
        start=time.monotonic()
        try:
            result,self.observed_provenance=bounded_call(self.factory,'process_region',(request,),{},
                self.budget)
            self.engine_version=self.observed_provenance.get('engine_version',self.engine_version)
            self.runtime_versions=self.observed_provenance.get('runtime_versions',self.runtime_versions)
            return result
        finally:
            self.attempts.append({'method':'SECONDARY_OCR','region_id':request.region.region_id,
                                  'duration_seconds':time.monotonic()-start})

    def provenance(self):
        return self.observed_provenance
