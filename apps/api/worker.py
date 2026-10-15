"""Fixed internal worker entry point. No shell, credential loading, OCR or cloud calls."""
import argparse
import json
from pathlib import Path
import resource
import socket
import time


def run(root,workspace,spec_path,output):
    # Bound native parsing/rendering as well as extraction; no provider can connect.
    resource.setrlimit(resource.RLIMIT_AS,(2_147_483_648,2_147_483_648))
    resource.setrlimit(resource.RLIMIT_CPU,(110,110))
    resource.setrlimit(resource.RLIMIT_FSIZE,(32_000_000,32_000_000))
    def blocked(*args,**kwargs):raise RuntimeError('OFFLINE_NETWORK_BLOCKED')
    socket.socket.connect=blocked;socket.socket.connect_ex=blocked;socket.create_connection=blocked
    from src.demo.contracts import load_json,save_json,seal,unseal
    from src.demo.samples import validate_dataset
    from src.demo.contracts import checked,identifier
    from src.demo.extraction import extract_side
    spec=unseal(load_json(spec_path))
    if Path(output).name!=identifier('job-',spec):raise ValueError('JOB_SPEC_INTEGRITY')
    path=checked(root,spec['dataset_id']+'/manifest.json')
    m=validate_dataset(path,workspace=workspace)
    s=next(s for s in m['samples'] if s['sample_id']==spec['sample_id'])
    if m['integrity_sha256']!=spec['manifest_sha256']:raise ValueError('SOURCE_BINDING_CHANGED')
    results={}; failures={};started=time.monotonic()
    for role in spec['sides']:
        try:
            results[role]=extract_side(m,s,role,directory=path.parent,workspace=workspace,semantic=spec['semantic'])
        except Exception:
            failures[role]='BOUNDED_SIDE_EXTRACTION_FAILED'
        save_json(Path(output)/'partial.json',seal({'sides':results,'failures':failures,'elapsed_seconds':time.monotonic()-started}))
    from src.demo.samples import validate_dataset
    validate_dataset(path,workspace=workspace)
    result={'sides':results,'failures':failures,'execution_kind':'FRESH_NATIVE_EXTRACTION',
        'elapsed_seconds':time.monotonic()-started,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'cloud_requests':0,'ocr_calls':0,'compliance_checked':False,'cross_document_matching':False,
        'manifest_sha256':m['integrity_sha256']}
    save_json(Path(output)/'results.json',seal(result))
    return 0 if results else 2


def main():
    parser=argparse.ArgumentParser()
    for name in ('root','workspace','spec','output'):parser.add_argument('--'+name,type=Path,required=True)
    a=parser.parse_args()
    try:return run(a.root,a.workspace,a.spec,a.output)
    except BaseException:return 2


if __name__=='__main__':raise SystemExit(main())
