#!/usr/bin/env python3
"""Prepare or independently validate local development crops; never calls OCR/cloud."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.demo.samples import CATALOG, prepare_dataset, validate_dataset
from src.demo.contracts import DemoError, PreparationConfig


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    choice=parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--dataset',choices=['oaks','san-gabriel','san_gabriel'])
    choice.add_argument('--all',action='store_true')
    choice.add_argument('--validate',action='store_true')
    parser.add_argument('--workspace',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output',type=Path,default=Path('outputs/demo_samples'))
    parser.add_argument('--max-samples',type=int,default=5)
    args=parser.parse_args(argv)
    names=list(CATALOG) if args.all or args.validate else [args.dataset.replace('-','_')]
    result=[]
    try:
        for name in names:
            if args.validate:
                m=validate_dataset(args.output/name/'manifest.json',workspace=args.workspace,independent=True)
            else:
                m=prepare_dataset(args.workspace,args.output,name,config=PreparationConfig(max_samples=args.max_samples))
            result.append({'dataset':name,'samples':len(m['samples']),'crops':sum(len(s['sides']) for s in m['samples']),
                'candidate_pairs':sum(len(s['sides'])==2 for s in m['samples']),'cloud_requests':0,
                'semantic_pairing':'UNVERIFIED','manifest':str(args.output/name/'manifest.json')})
    except (ValueError,OSError,KeyError,TypeError,IndexError):
        parser.exit(1,'Sample preparation/validation failed; inspect source identity, geometry, limits and destination. Historical outputs preserved.\n')
    print(json.dumps(result,indent=2));return 0


if __name__=='__main__':raise SystemExit(main())
