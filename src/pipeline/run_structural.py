"""Extract structural evidence from one PDF, independently of geotechnical input."""
import argparse
import json
import sys
from pathlib import Path

from ..ingestion.document_pair import create_structural_input
from ..ocr.integration import IntegratedOCRConfig, run_pair_ocr
from ..ocr.rendering import RenderConfig
from ..ocr.run_region_processing import _atomic_write
from ..evidence.extract_evidence import extract_run


def run_structural(pdf, output, *, project_id, workspace=None, pages=(), dpi=300,
                   secondary='doctr', table_backend='ruled', allow_holdout=False,
                   cache=None, resume_from=None, max_pixels=160_000_000,
                   max_crop_pixels=16_000_000, routing=None, context_assembly=False,
                   semantic_discovery=False):
    workspace = (workspace or Path.cwd()).resolve()
    pdf, output = Path(pdf).resolve(), Path(output).resolve()
    if output == pdf or output in pdf.parents:
        raise ValueError('Output cannot contain the source PDF')
    if output.exists() and any(output.iterdir()):
        raise FileExistsError('Use a fresh structural output directory')
    report = create_structural_input(pdf,project_id=project_id,workspace=workspace)
    config = IntegratedOCRConfig(render=RenderConfig(dpi=dpi,max_pixel_count=max_pixels),
        selected_pages=tuple(f'structural:{p}' for p in pages), secondary=secondary,
        enable_tables=table_backend!='none', table_backend='ruled' if table_backend=='none' else table_backend,
        geotechnical_guided=False, allow_holdout=allow_holdout, max_crop_pixels=max_crop_pixels,
        paddle_cache=str(workspace/'outputs/paddlex_cache'), doctr_cache=str(workspace/'outputs/doctr_cache'),routing=routing)
    ocr = run_pair_ocr(report,output,workspace=workspace,config=config,
        cache_root=Path(cache).resolve() if cache else workspace/'outputs/ocr_engine_cache',
        progress=True,resume_from=Path(resume_from) if resume_from else None)
    evidence = extract_run(output,output/'normalized_evidence',workspace=workspace,allow_holdout=allow_holdout)
    result = {'schema_version':1,'input_scope':'STRUCTURAL_ONLY','project_id':report.project_id,
        'source':report.to_dict(),'ocr_status_counts':ocr['status_counts'],
        'evidence_status_counts':evidence['status_counts'],'proposal_count':evidence['proposal_count'],
        'comparison_performed':False,'engineering_verified':False,
        'layers':{'raw':'ocr_tokens.jsonl','proposed':'normalized_evidence/evidence_proposals.jsonl',
                  'confirmed':'normalized_evidence/confirmed_evidence.jsonl',
                  'unresolved':'normalized_evidence/evidence_review_queue.jsonl'}}
    _atomic_write(output/'structural_extraction_summary.json',json.dumps(result,indent=2,sort_keys=True)+'\n')
    if context_assembly:
        from ..structural.run_context import emit_context
        # A resumed OCR export is a new source-input bundle. Assemble its context
        # afresh; offline context resume requires the identical saved input run.
        emit_context(output, output/'context', workspace=workspace, allow_holdout=allow_holdout)
    if semantic_discovery:
        from ..structural.run_discovery import emit_discovery
        emit_discovery(output/'semantic', input_dir=output, workspace=workspace, allow_holdout=allow_holdout)
    # Independent sidecars only: no changes to v1 evidence or summary payloads.
    from ..structural.run_diagnostics import emit_run
    try:
        emit_run(output, workspace=workspace, allow_holdout=allow_holdout)
    except (OSError, ValueError, KeyError, TypeError) as error:
        # Diagnostic failure must not change the result of an existing v1 run.
        # Report only the error class here; standalone diagnostics expose details.
        print(f'Structural diagnostics unavailable ({type(error).__name__}); '
              'v1 extraction outputs were preserved.', file=sys.stderr)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--structural',type=Path,required=True)
    parser.add_argument('--project-id',required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--workspace',type=Path,default=Path.cwd())
    parser.add_argument('--page',type=int,action='append',default=[],help='Force OCR on this 1-based page; other OCR-required pages remain explicitly skipped')
    parser.add_argument('--dpi',type=int,choices=(300,400),default=300)
    parser.add_argument('--secondary',choices=('doctr','tesseract','none'),default='doctr')
    parser.add_argument('--table-backend',choices=('ruled','pp_structure','none'),default='ruled')
    parser.add_argument('--allow-holdout',action='store_true',help='Explicit authorization for protected/exposed source documents')
    parser.add_argument('--cache',type=Path)
    parser.add_argument('--resume-from',type=Path)
    parser.add_argument('--max-pixels',type=int,default=160_000_000)
    parser.add_argument('--max-crop-pixels',type=int,default=16_000_000)
    parser.add_argument('--region-routing',action='store_true',help='Opt in to bounded structural region routing; legacy remains default')
    parser.add_argument('--context-assembly',action='store_true',help='Opt in to independent source-grounded context sidecars; never adds confirmed evidence')
    parser.add_argument('--semantic-discovery',action='store_true',help='Opt in to parallel v2 semantic proposals; never adds confirmed evidence')
    parser.add_argument('--routing-max-regions',type=int,default=32)
    parser.add_argument('--routing-max-render-pixels',type=int,default=16_000_000)
    parser.add_argument('--routing-max-crop-pixels',type=int,default=4_194_304)
    parser.add_argument('--routing-max-total-pixels',type=int,default=32_000_000)
    parser.add_argument('--routing-max-seconds',type=float,default=900)
    parser.add_argument('--routing-region-seconds',type=float,default=180)
    parser.add_argument('--routing-max-memory-mb',type=int,default=4096)
    parser.add_argument('--routing-context-padding',type=float,default=18)
    parser.add_argument('--routing-no-fallback',action='store_true')
    args = parser.parse_args(argv)
    try:
        from ..structural.router import RoutingPolicy
        routing=RoutingPolicy(max_regions=args.routing_max_regions,max_render_pixels=args.routing_max_render_pixels,
            max_crop_pixels=args.routing_max_crop_pixels,max_total_pixels=args.routing_max_total_pixels,
            max_seconds=args.routing_max_seconds,region_seconds=args.routing_region_seconds,
            max_memory_mb=args.routing_max_memory_mb,context_padding_points=args.routing_context_padding,
            full_page_fallback=not args.routing_no_fallback) if args.region_routing else None
        result = run_structural(args.structural,args.output,project_id=args.project_id,workspace=args.workspace,
            pages=args.page,dpi=args.dpi,secondary=args.secondary,table_backend=args.table_backend,
            allow_holdout=args.allow_holdout,cache=args.cache,resume_from=args.resume_from,
            max_pixels=args.max_pixels,max_crop_pixels=args.max_crop_pixels,routing=routing,
            context_assembly=args.context_assembly,semantic_discovery=args.semantic_discovery)
    except (OSError,ValueError,KeyError) as error:
        parser.exit(1,f'Structural extraction failed: {error}\n')
    print(json.dumps(result,indent=2,sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
