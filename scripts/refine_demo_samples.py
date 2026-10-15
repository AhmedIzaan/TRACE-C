#!/usr/bin/env python3
"""Opt-in local source-only curated campaign; no OCR, cloud or API integration."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.demo_library.campaign import prepare,validate,DEFAULT_VISUAL
from src.demo_library.ranking import CurationConfig


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--prepare',action='store_true')
    mode.add_argument('--validate',action='store_true')
    parser.add_argument('--workspace',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output',type=Path,default=Path('outputs/demo_samples_curated_01'))
    parser.add_argument('--max-samples',type=int,choices=[3,4,5],default=5)
    parser.add_argument('--visual-sample',type=Path,help='Existing source-bound registered local development sample')
    args=parser.parse_args(argv)
    try:
        if args.validate:result=validate(args.output,workspace=args.workspace)
        else:
            visual=args.visual_sample
            default=args.workspace/DEFAULT_VISUAL
            if visual is None and default.is_file():visual=default
            ms=prepare(args.workspace,args.output,config=CurationConfig(max_samples=args.max_samples),visual_path=visual)
            result={'datasets':{m['dataset_id']:len(m['samples']) for m in ms},
                'campaign':str(args.output),'visual_source_available':visual is not None,'cloud_requests':0,'ocr_calls':0}
    except (ValueError,OSError,KeyError,TypeError,IndexError):
        parser.exit(1,'Curation failed: inspect source identities, manifests, resource limits and fresh destination. Historical campaigns preserved.\n')
    print(json.dumps(result,indent=2));return 0


if __name__=='__main__':raise SystemExit(main())
