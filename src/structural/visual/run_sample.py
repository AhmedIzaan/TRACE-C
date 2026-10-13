"""Opt-in bounded PDF sample CLI; default-disabled, proposal-only, no evidence writes."""
import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path

from ...ocr.checkpoints import _check_path, _durable_write
from ..context_schema import canonical
from .authorization import CloudAuthorization, load_key, pilot_limits
from .contracts import Limits, Mode, TASKS
from .coordinates import COORDINATE_VERSION
from .normalized_coordinates import NORMALIZED_VERSION
from .samples import register, load_sample, run_sample, inspect_result, sample_report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command',required=True)
    p = commands.add_parser('register')
    p.add_argument('--pdf',type=Path,required=True); p.add_argument('--output',type=Path,required=True)
    p.add_argument('--workspace',type=Path,default=Path.cwd()); p.add_argument('--project-id',required=True)
    p.add_argument('--page',type=int,required=True); p.add_argument('--bbox',type=float,nargs=4,required=True)
    p.add_argument('--task',choices=TASKS,required=True); p.add_argument('--reason',required=True)
    p.add_argument('--padding',type=float,default=18)
    p.add_argument('--local-source-approved',action='store_true')
    p.add_argument('--allow-exposed-regression',action='store_true',help='Local-only exposed regression permission; reserved sources remain blocked')
    p.add_argument('--reference',help='Optional human transcription, excluded from requests')
    for command in ('view','prepare','authorization-template'):
        p = commands.add_parser(command); p.add_argument('--sample',type=Path,required=True)
        p.add_argument('--workspace',type=Path,default=Path.cwd())
        if command=='authorization-template':
            p.add_argument('--model',required=True); p.add_argument('--pilot-id',required=True)
            p.add_argument('--coordinate-contract', choices=(COORDINATE_VERSION, NORMALIZED_VERSION), default=COORDINATE_VERSION)
    p = commands.add_parser('run')
    p.add_argument('--sample',type=Path,required=True); p.add_argument('--output',type=Path,required=True)
    p.add_argument('--mode',choices=[v.value for v in Mode],default='DISABLED')
    p.add_argument('--model',default='gemini-2.5-flash'); p.add_argument('--authorization',type=Path)
    p.add_argument('--confirm-live',action='store_true',help='Operator confirmation; cannot replace exact owner-approved crop consent')
    p.add_argument('--workspace',type=Path,default=Path.cwd()); p.add_argument('--resume-from',type=Path)
    p.add_argument('--limits',type=Path,help='Explicit pilot limits JSON; LIVE remains capped at three requests and zero retries')
    for command in ('inspect','validate','report','overlay'):
        p = commands.add_parser(command); p.add_argument('--sample',type=Path,required=True)
        p.add_argument('--output',type=Path,required=True)
        p.add_argument('--workspace',type=Path,default=Path.cwd())
        if command == 'overlay':
            p.add_argument('--destination', type=Path, required=True)
    p = commands.add_parser('key-status'); p.add_argument('--workspace',type=Path,default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        if args.command=='key-status':
            print('GEMINI_API_KEY detected: '+('YES' if load_key(args.workspace) else 'NO'))
            return 0
        if args.command=='register':
            result = register(args.pdf,args.output,workspace=args.workspace,project_id=args.project_id,
                page=args.page,bbox=args.bbox,task=args.task,reason=args.reason,padding=args.padding,
                local_source_approved=args.local_source_approved,allow_exposed=args.allow_exposed_regression,
                reference=args.reference)
        elif args.command in ('view','prepare','authorization-template'):
            body, selection, request = load_sample(args.sample,workspace=args.workspace)
            if args.command=='view':
                result = body
            elif args.command=='prepare':
                result = {'source':selection.source,'selection_id':selection.manifest()['selection_id'],
                    'crop_bounds':selection.bbox_pdf,'crop_sha256':request.manifest['crop_sha256'],
                    'image_pixels':request.render['pixel_width']*request.render['pixel_height'],
                    'image_bytes':Path(request.image_path).stat().st_size,'task':selection.task,
                    'transmission_scope':'ONE_BOUNDED_PNG_AND_TASK_INSTRUCTION; NO_FULL_PDF; NO_REFERENCE',
                    'cloud_authorization_status':'NOT_AUTHORIZED','requests':0}
            else:
                result = asdict(CloudAuthorization(selection.source['document_id'],selection.source['document_sha256'],
                    'gemini',True,'BOUNDED_IMAGE_CROPS_ONLY',pilot_limits(),pilot_id=args.pilot_id,model=args.model,
                    approved_crops={selection.manifest()['selection_id']:request.manifest['crop_sha256']},
                    coordinate_contract_version=args.coordinate_contract))
        elif args.command=='run':
            mode = Mode(args.mode)
            limits = Limits(**json.loads(args.limits.read_text())) if args.limits and mode!=Mode.DISABLED else pilot_limits()
            auth = None
            if mode==Mode.LIVE:
                if not args.confirm_live or args.authorization is None:
                    raise ValueError('LIVE requires exact consent and operator confirmation')
                _check_path(args.authorization)
                value = json.loads(args.authorization.read_text())
                value['limits'] = Limits(**value['limits'])
                value['operator_confirmed'] = False  # Files cannot silently supply the CLI confirmation.
                auth = replace(CloudAuthorization(**value),operator_confirmed=args.confirm_live)
                body, selection, request = load_sample(args.sample,workspace=args.workspace)
                from .contracts import Config
                config = Config(mode=mode,provider='gemini',model=args.model,limits=limits,
                                padding_points=request.manifest['config']['padding_points'])
                if not auth.permits_selection(selection,config) or not auth.permits_request(
                    replace(request,manifest={**request.manifest,'model':args.model,
                        'provider_coordinate_contract':auth.coordinate_contract_version}),config):
                    raise ValueError('No exact source/crop cloud consent')
                # Read only the registered workspace's existing .env after the consent gate.
                load_key(args.workspace)
            result = run_sample(args.sample,args.output,mode=mode,model=args.model,
                                authorization=auth,resume_from=args.resume_from,limits=limits,workspace=args.workspace)
        else:
            result = inspect_result(args.sample,args.output,workspace=args.workspace)
            if args.command=='overlay':
                from .review_overlay import write_review_overlay
                destination = write_review_overlay(args.sample, args.output, args.destination, workspace=args.workspace)
                result = {'review_artifact': str(destination), 'confirmed_evidence_added': 0}
            elif args.command=='report':
                destination=args.output/'sample_results.md'; _check_path(destination)
                if destination.exists():
                    raise ValueError('Preserve existing sample reports')
                _durable_write(destination,sample_report(args.sample,args.output,workspace=args.workspace))
                result={'report':str(destination),'source_correctness':'NOT_VERIFIED','confirmed_evidence_added':0}
            elif args.command=='validate':
                result={'valid':True,'confirmed_evidence_added':0}
        print(canonical(result))
        return 0
    except (OSError,ValueError,TypeError,KeyError,IndexError,RuntimeError):
        parser.exit(1,'Sample operation failed: invalid source, consent, configuration or artifact; no evidence changed.\n')


if __name__=='__main__':
    raise SystemExit(main())
