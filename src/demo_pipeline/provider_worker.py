"""Separate opt-in cloud process. No caller except an exact authorized server plan."""
from pathlib import Path
import argparse
from .visual import Consent,run_boundary
from src.demo.contracts import load_json,unseal,save_json,seal,checked
from src.structural.visual.contracts import Config,Limits,Mode
from src.structural.visual.authorization import CloudAuthorization


def run(spec_path):
    spec=unseal(load_json(spec_path));workspace=Path(spec['workspace'])
    path=Path(spec['manifest_path']);m=load_json(path);unseal(m)
    if m['integrity_sha256']!=spec['manifest_sha256']:raise ValueError('SOURCE_MANIFEST_CHANGED')
    s=next(s for s in m['samples'] if s['sample_id']==spec['sample_id'])
    raw=spec['consent'];c=dict(raw['config']);c['mode']=Mode(c['mode']);c['limits']=Limits(**c['limits']);config=Config(**c)
    auth=dict(raw['authorization']);auth['limits']=Limits(**auth['limits'])
    consent=Consent(raw['sample_id'],raw['role'],raw['crop_sha256'],raw['expires_at'],CloudAuthorization(**auth),config)
    result=run_boundary(path,m,s,spec['role'],workspace,Path(spec['output']),Path(spec['pilots']),
        consent=consent,verification_ready=True,allow_live=True)
    save_json(Path(spec_path).parent/'execution_result.json',seal(result));return 0


def main():
    p=argparse.ArgumentParser();p.add_argument('--spec',type=Path,required=True);a=p.parse_args()
    try:return run(a.spec)
    except BaseException:return 2
if __name__=='__main__':raise SystemExit(main())
