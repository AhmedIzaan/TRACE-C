"""Independent bounded PDF samples; no full OCR run or evidence promotion."""
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import tempfile

import pymupdf as fitz

from ...ingestion.document_pair import create_structural_input
from ...ocr.checkpoints import _check_path, _durable_write
from ...ocr.integration import _holdout_hashes
from ...ocr.rendering import sha256_file
from ..context_schema import canonical, identifier
from ..router import RunBudget, RoutingPolicy
from .authorization import CloudAuthorization, pilot_limits
from .contracts import Authorization, Config, Mode, Request, Selection
from .requests import prepare_request, validate_request
from .run_visual import execute, validate_export, FILES


def _digest(body):
    return hashlib.sha256(canonical(body).encode()).hexdigest()


def _exposed(workspace, digest):
    for path in (Path(workspace)/'benchmarks/diagnostic_crops').glob('*/selection.json'):
        value = json.loads(path.read_text())
        if 'SOURCE_CHECKED_EXPOSED_REGRESSION' in value.get('selection_status',''):
            if value.get('documents',{}).get('structural',{}).get('sha256') == digest:
                return True
    return False


def register(pdf, output, *, workspace, project_id, page, bbox, task, reason,
             local_source_approved=False, allow_exposed=False, padding=18, reference=None):
    if local_source_approved is not True:
        raise ValueError('Explicit local source approval required; never cloud consent')
    pdf, output, workspace = Path(pdf), Path(output), Path(workspace)
    _check_path(pdf); _check_path(output)
    pdf, output = pdf.resolve(), output.resolve()
    if 'test_data' in {p.casefold() for p in pdf.parts}:
        raise ValueError('Reserved test_data cannot be used for development samples')
    if output == pdf or output in pdf.parents or (output.exists() and any(output.iterdir())):
        raise ValueError('Sample destination must be fresh and cannot contain the source')
    report = create_structural_input(pdf,project_id=project_id,workspace=workspace)
    digest = report.structural.document_sha256
    if digest in _holdout_hashes(workspace) and not (allow_exposed is True and _exposed(workspace,digest)):
        raise ValueError('Protected holdout is not an exposed development source')
    source = {k:asdict(report.structural)[k] for k in ('document_id','document_sha256','source_path')}
    if type(page) is not int or page < 1:
        raise ValueError('Page is 1-based')
    with fitz.open(pdf) as doc:
        p = doc[page-1]
        source.update(page_number=page, coordinate_frame='ROTATED_PAGE_POINTS',
                      page_width_points=p.rect.width, page_height_points=p.rect.height,
                      page_rotation_degrees=p.rotation)
    config = Config(mode=Mode.MOCK, limits=pilot_limits(), padding_points=padding)
    # Validate the requested geometry before deterministic page-bound context padding.
    region = identifier('sample-region-', {'source':source, 'bbox':bbox, 'task':task, 'reason':reason})
    selected = Selection(source,tuple(bbox),region,task,reason)
    from .requests import validate_selection
    validate_selection(selected,pdf,[])
    bounds = (max(0,bbox[0]-padding),max(0,bbox[1]-padding),
              min(source['page_width_points'],bbox[2]+padding),min(source['page_height_points'],bbox[3]+padding))
    selected = replace(selected,bbox_pdf=bounds)
    auth = Authorization(source['document_id'],digest,'mock',False,'BOUNDED_IMAGE_CROPS_ONLY',config.limits)
    request = prepare_request(selected,pdf,[],output/'crop_cache',config,auth,
                              RunBudget(RoutingPolicy(max_seconds=120,region_seconds=30,max_memory_mb=512)))
    body = {'schema_version':1,'artifact_type':'TRACE_C_PDF_SAMPLE_V1','pdf_path':str(pdf),
            'workspace':str(workspace.resolve()),'local_source_approved':True,'allow_exposed':allow_exposed,
            'requested_bbox_pdf':list(bbox),'selection':selected.manifest(),
            'request':request.manifest,'image_path':str(Path(request.image_path).relative_to(output)),
            'reference_transcription':reference,'cloud_authorization_status':'NOT_AUTHORIZED',
            'engineering_verified':False,'comparison_ready':False}
    body['sample_sha256'] = _digest(body)
    _durable_write(output/'sample.json',canonical(body)+'\n')
    return json.loads(canonical(body))


def load_sample(path, *, workspace=None):
    """Validate original PDF, crop, metadata and an independent fresh PDF render."""
    path = Path(path); _check_path(path)
    body = json.loads(path.read_text()); digest = body.pop('sample_sha256')
    if _digest(body) != digest or body['artifact_type'] != 'TRACE_C_PDF_SAMPLE_V1':
        raise ValueError('Sample manifest integrity mismatch')
    trusted_workspace=Path(workspace or Path.cwd()).resolve()
    if Path(body['workspace']).resolve()!=trusted_workspace:
        raise ValueError('Sample workspace must match the independently supplied operator workspace')
    if (body['local_source_approved'] is not True or body['cloud_authorization_status'] != 'NOT_AUTHORIZED'
            or body['engineering_verified'] is not False or body['comparison_ready'] is not False):
        raise ValueError('Invalid local sample state')
    pdf = Path(body['pdf_path']); _check_path(pdf)
    if 'test_data' in {p.casefold() for p in pdf.resolve().parts}:
        raise ValueError('Reserved source')
    source = body['selection']['source']
    authoritative=asdict(create_structural_input(pdf,project_id='sample_validation',workspace=trusted_workspace).structural)
    if any(source[k]!=authoritative[k] for k in ('document_id','document_sha256','source_path')):
        raise ValueError('Sample document identity is not authoritative')
    if source['document_sha256'] in _holdout_hashes(trusted_workspace) and not (
            body['allow_exposed'] is True and _exposed(trusted_workspace,source['document_sha256'])):
        raise ValueError('Protected source')
    selected = dict(body['selection']); selected.pop('selection_id')
    selection = Selection(**selected)
    config = Config(mode=Mode.MOCK,limits=pilot_limits(),padding_points=body['request']['config']['padding_points'])
    image = path.parent / body['image_path']
    _check_path(image)
    if not image.resolve().is_relative_to(path.parent.resolve()):
        raise ValueError('Sample image outside its bundle')
    request = Request(body['request'],str(image),body['request']['render'],())
    validate_request(request,pdf,config)
    if canonical(selection.manifest()) != canonical(request.manifest['selection']):
        raise ValueError('Sample selection mismatch')
    auth = Authorization(source['document_id'],source['document_sha256'],'mock',False,'BOUNDED_IMAGE_CROPS_ONLY',config.limits)
    with tempfile.TemporaryDirectory(prefix='trace-c-sample-check-') as directory:
        original = prepare_request(selection,pdf,[],Path(directory),config,auth,
            RunBudget(RoutingPolicy(max_seconds=120,region_seconds=30,max_memory_mb=512)))
        if canonical(original.manifest) != canonical(request.manifest):
            raise ValueError('Sample pixels are not the original PDF crop')
    body['sample_sha256'] = digest
    return body, selection, request


def run_sample(path, output, *, mode=Mode.DISABLED, model='gemini-2.5-flash',
               authorization=None, provider=None, resume_from=None, limits=None, workspace=None):
    if mode == Mode.DISABLED:
        return {'status':'DISABLED','cloud_requests':0}
    body, selection, request = load_sample(path,workspace=workspace)
    config = Config(mode=mode,model=model if mode==Mode.LIVE else 'offline-fixture-v1',
                    provider='gemini' if mode==Mode.LIVE else 'mock',limits=limits or pilot_limits(),
                    padding_points=request.manifest['config']['padding_points'])
    if mode == Mode.MOCK:
        authorization = Authorization(selection.source['document_id'],selection.source['document_sha256'],
                                      'mock',False,'BOUNDED_IMAGE_CROPS_ONLY',config.limits)
    # The registered bundle is immutable and code-bound; no full-document verification claim.
    output = Path(output); _check_path(output)
    if output.resolve() == Path(path).parent.resolve() or output.resolve() in Path(path).resolve().parents:
        raise ValueError('Sample execution cannot overwrite its registered input')
    return execute([selection],output,pdf=body['pdf_path'],tokens=[],config=config,
        authorization=authorization,provider=provider,verification_ready=False,standalone=True,
        input_binding={'input_sha256':{str(Path(path).resolve()):sha256_file(Path(path))}},resume_from=resume_from,
        pilot_directory=Path(workspace or Path.cwd()).resolve()/'outputs/visual_pilots')


def inspect_result(sample_path, output, *, workspace=None):
    body, selection, request = load_sample(sample_path,workspace=workspace)
    output = Path(output)
    summary = json.loads((output/FILES[3]).read_text())
    policy = summary['policy']; value = dict(policy['config']); value['mode'] = Mode(value['mode'])
    from .contracts import Limits
    value['limits'] = Limits(**value['limits']); config = Config(**value)
    auth_value = dict(policy['authorization']) if policy['authorization'] else None
    auth = None
    if auth_value:
        auth_value['limits'] = Limits(**auth_value['limits'])
        auth = (CloudAuthorization if config.mode==Mode.LIVE else Authorization)(**auth_value)
    if (canonical(policy['selections']) != canonical([selection.manifest()]) or not policy['standalone_diagnostic']
            or policy['verification_ready'] is not False):
        raise ValueError('Results are not this standalone sample')
    validate_export(output,pdf=body['pdf_path'],tokens=[],config=config,authorization=auth)
    proposals = [json.loads(line) for line in (output/FILES[1]).read_text().splitlines()]
    decisions = [json.loads(line) for line in (output/FILES[0]).read_text().splitlines()]
    return {'sample_sha256':body['sample_sha256'],'page':selection.source['page_number'],
            'crop_sha256':request.manifest['crop_sha256'],'decisions':decisions,'proposals':proposals,
            'reference_transcription':body['reference_transcription'],
            'source_correctness':'NOT_VERIFIED','confirmed_evidence_added':0,
            'cloud_request_count_kind':'ADMITTED_UPPER_BOUND','cloud_requests':summary['cloud_requests']}


def sample_report(sample_path, output, *, workspace=None):
    result = inspect_result(sample_path,output,workspace=workspace)
    lines = ['# Source-bound sample results','',
        'All interpretations require human review. Source correctness: NOT VERIFIED.',
        'No confirmed evidence added. Cloud request count is an admitted upper bound.',
        '',f"Page: {result['page']}; crop SHA-256: `{result['crop_sha256']}`",'',
        '| Proposed visible text | Status | Original PDF coordinates | Review reasons |',
        '|---|---|---|---|']
    def cell(value):
        return str(value).replace('|','\\|').replace('\n','<br>').replace('\r','')
    for proposal in result['proposals']:
        lines.append('| ' + ' | '.join(map(cell,(proposal['observation']['text'],proposal['status'],
                    proposal['polygon_pdf'],proposal['reason_codes']))) + ' |')
    if not result['proposals']:
        lines.append('| No validated observations | '+cell(result['decisions'][0]['status'])+' | — | '+cell(result['decisions'][0]['reason_codes'])+' |')
    lines += ['', 'Human reference (excluded from provider input): '+cell(result['reference_transcription'] or 'NOT PROVIDED'),
              '', 'No accuracy, engineering completeness or monetary-cost claim is made.','']
    return '\n'.join(lines)
