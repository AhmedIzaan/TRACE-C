"""Fixed offline worker. No credential loading or live provider invocation."""
from pathlib import Path
import argparse,resource
from src.demo.contracts import load_json,unseal,save_json,seal,identifier,checked
from .readers import block_network
from .contracts import Profile,AuthenticatedArtifacts,code_binding,model_binding
from .engine import execute_side


def run(root,workspace,spec_path,output,cache):
    block_network();output=Path(output);workspace=Path(workspace)
    resource.setrlimit(resource.RLIMIT_FSIZE,(32_000_000,)*2)
    spec=unseal(load_json(spec_path));profile=Profile(**spec['profile'])
    if spec['code_binding']!=code_binding() or spec['models']!=model_binding(workspace,profile):raise ValueError('EXECUTION_BINDING_CHANGED')
    manifest_path=checked(root,spec['dataset_id']+'/manifest.json');manifest=load_json(manifest_path);unseal(manifest)
    if manifest['integrity_sha256']!=spec['manifest_sha256']:raise ValueError('MANIFEST_CHANGED')
    sample=next(s for s in manifest['samples'] if s['sample_id']==spec['sample_id'])
    if identifier('curated-sample-',{k:v for k,v in sample.items() if k!='sample_id'})!=sample['sample_id']:raise ValueError('SAMPLE_CHANGED')
    store=AuthenticatedArtifacts(Path(cache).parent.parent);sides={};failures={};all_stages={}
    for role in spec['sides']:
        def journal(stages):
            all_stages[role]=list({s['stage']:s for s in stages}.values())
            store.write(output/'progress.json',{'stages':all_stages})
        try:
            sides[role]=execute_side(manifest_path,manifest,sample,role,workspace,Path(cache)/role,profile,store=store,journal=journal)
        except Exception as error:
            import traceback
            frames=traceback.extract_tb(error.__traceback__)
            frame=next((f for f in reversed(frames) if '/src/' in f.filename),None)
            failures[role]={'code':'BOUNDED_SIDE_FAILED','category':type(error).__name__ if type(error).__name__ in {'DemoError','ValueError','RuntimeError','KeyError','TypeError','MemoryError','CheckpointError','OSError'} else 'UNEXPECTED_ERROR',
                'module':Path(frame.filename).name if frame else None,'line':frame.lineno if frame else None}
            stages=all_stages.get(role,[])
            if stages:
                active=next((s for s in reversed(stages) if s['status']=='RUNNING'),stages[-1])
                active.update(status='FAILED',safe_reason_code='BOUNDED_SIDE_FAILED')
                store.write(output/'progress.json',{'stages':all_stages})
        store.write(output/'partial.json',{'sides':sides,'failures':failures})
    store.write(output/'offline.json',{'sides':sides,'failures':failures,'cloud_requests':0,'ocr_scope':'REGISTERED_CROPS_ONLY'})
    return 0 if sides else 2


def main():
    p=argparse.ArgumentParser()
    for name in ('root','workspace','spec','output','cache'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args()
    try:return run(a.root,a.workspace,a.spec,a.output,a.cache)
    except BaseException:return 2
if __name__=='__main__':raise SystemExit(main())
