"""Post-extraction structural-only mock visual export; never modifies evidence."""
import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import random
import time

from ...ocr.checkpoints import Checkpoints, CheckpointError, _check_path, _durable_write
from ...ocr.rendering import sha256_file
from ..context_schema import canonical, identifier
from ..processing import read_artifact
from ..resources import bounded_call
from ..router import RunBudget, RoutingPolicy, BudgetExceeded
from ..run_context import prepare_context, validate_context
from .contracts import Authorization, Config, Limits, Mode, Request, Selection, Status, decision
from .providers import MockProvider, OfflineFactory
from .requests import authorized, prepare_request, validate_request
from .validation import RESPONSE_SCHEMA, InvalidResponse, validate_response
from .failure_diagnostics import failure_diagnostic, validate_diagnostic
from .coordinates import COORDINATE_VERSION
from .normalized_coordinates import NORMALIZED_VERSION, adapt_normalized, validate_records

FILES = ('visual_requests.jsonl', 'visual_proposals.jsonl', 'visual_diagnostics.json', 'visual_summary.json')


def validated_result(selection, request, raw, limits, metadata=None):
    if metadata is not None:
        metadata = validated_metadata(metadata)
    local_raw, records = raw, None
    try:
        if metadata is not None and metadata.get('coordinate_contract_version') == NORMALIZED_VERSION:
            local_raw, records = adapt_normalized(raw, request, limits)
        proposals=validate_response(local_raw,request,limits)
    except InvalidResponse as error:
        if records is not None:
            for record in records:
                record.update(validation_status='REJECTED', rejection='CANONICAL_VALIDATION_FAILED')
            error.provider_coordinates = validate_records(records)
        raise
    if records is not None:
        for record in records:
            record.update(validation_status='PASSED', rejection=None)
        if 'coordinate_records' in metadata and metadata['coordinate_records'] != records:
            raise InvalidResponse('INVALID_PROVIDER_METADATA')
        metadata = {**metadata, 'coordinate_records': validate_records(records)}
    result = decision(selection,Status.REVIEW_REQUIRED if proposals else Status.UNSUPPORTED,
        'UNVERIFIED_VISUAL_PROPOSALS' if proposals else 'NO_SUPPORTED_VISUAL_OBSERVATIONS',
        request=request.manifest,proposals=proposals,raw=raw,
        usage={'input_tokens':None,'output_tokens':None})
    if metadata is not None:
        result['provider_metadata'] = validated_metadata(metadata)
        result['usage'] = result['provider_metadata']['usage']
    return result


def validated_metadata(value):
    """Only bounded non-content transport telemetry enters durable sidecars."""
    import math
    base = {'usage', 'elapsed_seconds', 'provider_status', 'monetary_cost'}
    extra = {'http_status', 'finish_reason', 'coordinate_contract_version'}
    if not isinstance(value, dict) or set(value) not in (base, base | extra, base | extra | {'coordinate_records'}):
        raise InvalidResponse('INVALID_PROVIDER_METADATA')
    if extra <= set(value):
        code = value['http_status']
        if ((code is not None and (type(code) is not int or not 200 <= code <= 299))
                or value['finish_reason'] != 'STOP' or value['coordinate_contract_version'] not in (COORDINATE_VERSION, NORMALIZED_VERSION)):
            raise InvalidResponse('INVALID_PROVIDER_METADATA')
    if 'coordinate_records' in value:
        try:
            if value['coordinate_contract_version'] != NORMALIZED_VERSION:
                raise ValueError('Invalid normalized coordinate diagnostics')
            validate_records(value['coordinate_records'])
        except ValueError:
            raise InvalidResponse('INVALID_PROVIDER_METADATA') from None
    if value['monetary_cost'] is not None or value['provider_status'] != 'RESPONSE_RECEIVED':
        raise InvalidResponse('INVALID_PROVIDER_METADATA')
    elapsed = value['elapsed_seconds']
    if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0:
        raise InvalidResponse('INVALID_PROVIDER_METADATA')
    if set(value['usage']) != {'input_tokens','output_tokens','total_tokens','thinking_tokens'} or any(
            v is not None and (type(v) is not int or v < 0) for v in value['usage'].values()):
        raise InvalidResponse('INVALID_PROVIDER_METADATA')
    return value


def check_inputs(binding):
    if not binding:
        return
    for name, expected in binding.get('input_sha256',{}).items():
        path=Path(name)
        _check_path(path)
        if (sha256_file(path) if path.is_file() else None) != expected:
            raise CheckpointError('Visual upstream input missing or changed')
    if 'dependency_code_sha256' in binding:
        from ..run_diagnostics import _code_binding
        if binding['dependency_code_sha256'] != _code_binding():
            raise CheckpointError('Visual upstream dependency code changed')


def select_requests(prepared, contexts=(), routes=(), *, padding=18, max_selections=16):
    """Use authoritative exported tokens, never raw route-token-ID-only joins."""
    by_page = prepared['tokens']
    pages = {int(p['page']): p for p in prepared['pages']}
    selections, seen = [], set()
    candidates = []
    for route in routes:
        for region in route['regions']:
            if region['origin'] in ('VECTOR_GRID', 'RASTER_GAP', 'VECTOR_GEOMETRY'):
                candidates.append((region['source']['page_number'], region['bbox_pdf'], region['region_id'],
                    'TABLE' if region['origin']=='VECTOR_GRID' else 'ANNOTATION', 'ROUTING_UNKNOWN_CONTENT'))
    for record in contexts:
        if record['record_type']=='OBJECT' and record['kind']=='NOTE_BLOCK':
            points = [p for c in record['citations'] for p in c['polygon_pdf']]
            if points:
                candidates.append((record['source']['page_number'],
                    [min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points)],
                    record['id'], 'NOTE', 'SOURCE_GROUNDED_NOTE_CONTEXT'))
    for number, tokens in sorted(by_page.items()):
        for token in sorted(tokens, key=lambda t:t['token_id']):
            if token['source']=='OCR' and token['hypothesis_role']=='PRIMARY' and token['review_action'] != 'KEEP_PRIMARY':
                points = token['polygon_pdf']
                candidates.append((number, [min(p[0] for p in points), min(p[1] for p in points),
                    max(p[0] for p in points), max(p[1] for p in points)], token.get('region_id') or token['token_id'],
                    'OCR_DISAGREEMENT', 'UNRESOLVED_PRIMARY_READING'))
    # Stable priority and geometry ordering. Finite planning with visible omissions.
    priority = {'OCR_DISAGREEMENT':0, 'TABLE':1, 'NOTE':2, 'ANNOTATION':3}
    candidates.sort(key=lambda c:(priority[c[3]], c[0], c[1], c[2]))
    for number, bbox, region_id, task, reason in candidates:
        page = pages[number]
        width, height = float(page['page_width']), float(page['page_height'])
        box = (max(0,bbox[0]-padding),max(0,bbox[1]-padding),min(width,bbox[2]+padding),min(height,bbox[3]+padding))
        key = (number, box, task)
        if key in seen:
            continue
        seen.add(key)
        source_token = next(iter(by_page[number]), None)
        source = ({k:source_token[k] for k in ('document_id','document_sha256','source_path','page_number','coordinate_frame')}
                  if source_token else {**prepared['source'], 'page_number':number, 'coordinate_frame':'ROTATED_PAGE_POINTS'})
        source.update(page_width_points=width, page_height_points=height,
                      page_rotation_degrees=prepared['rotations'][number])
        ids = tuple(sorted(t['token_id'] for t in by_page[number]
            if all(box[0]<=x<=box[2] and box[1]<=y<=box[3] for x,y in t['polygon_pdf'])))
        selections.append(Selection(source, box, region_id, task, reason, ids))
    return selections[:max_selections], max(0,len(selections)-max_selections)


def verification_complete(tokens, comparisons):
    """Optional proposals never take priority over absent mandatory readers."""
    checked = {ref for c in comparisons if c.get('secondary_token_ids')
               for ref in c.get('primary_token_ids', ())}
    return all(t['source'] != 'OCR' or t['hypothesis_role'] != 'PRIMARY' or t['token_id'] in checked for t in tokens)


class Ledger:
    def __init__(self, limits, saved=None):
        self.limits = limits
        self.saved = saved or {'attempts':[], 'elapsed_seconds':0}
        self.started = time.monotonic()

    @property
    def remaining(self):
        return self.limits.total_seconds-self.saved['elapsed_seconds']-(time.monotonic()-self.started)

    def reserve(self, selection):
        attempts = self.saved['attempts']
        doc, page, region = selection.source['document_sha256'], selection.source['page_number'], selection.region_id
        for count, limit in ((len(attempts),self.limits.per_run),
            (sum(a['document']==doc for a in attempts),self.limits.per_document),
            (sum(a['document']==doc and a['page']==page for a in attempts),self.limits.per_page),
            (sum(a['document']==doc and a['page']==page and a['region']==region for a in attempts),self.limits.per_region)):
            if count >= limit:
                raise BudgetExceeded('REQUEST_BUDGET_EXHAUSTED')
        if self.remaining <= 0:
            raise BudgetExceeded('EXECUTION_TIME_BUDGET_EXHAUSTED')
        if sum(time.time()-a['time'] < 60 for a in attempts) >= self.limits.per_minute:
            raise BudgetExceeded('LOCAL_RATE_LIMIT')
        attempts.append({'document':doc,'page':page,'region':region,'time':time.time()})

    def snapshot(self):
        return {**self.saved, 'elapsed_seconds': self.saved['elapsed_seconds']+time.monotonic()-self.started}


def execute(selections, output, *, pilot_directory=None, **kwargs):
    """LIVE admission additionally requires a shared, locked pilot ledger."""
    config = kwargs.get('config',Config())
    authorization = kwargs.get('authorization')
    if config.mode==Mode.LIVE and authorization and all(
            authorized(s,config,authorization) is None for s in selections):
        if pilot_directory is None:
            raise ValueError('LIVE requires a persistent pilot directory')
        from .pilots import pilot_store
        with pilot_store(pilot_directory,config,authorization) as store:
            return _execute(selections,output,pilot_store=store,**kwargs)
    return _execute(selections,output,**kwargs)


def _execute(selections, output, *, pdf, tokens, config=Config(), authorization=None,
            provider=None, input_binding=None, verification_ready=True, resume_from=None,
            omitted_selections=0, standalone=False, pilot_store=None):
    """Sequential opt-in proposals; standalone diagnostic samples never claim OCR verification."""
    if config.mode == Mode.DISABLED:
        return {'status':'DISABLED', 'cloud_requests':0}
    output, pdf = Path(output), Path(pdf)
    check_inputs(input_binding)
    _check_path(output)
    _check_path(pdf)
    output = output.resolve()
    if output == pdf or output in pdf.parents:
        raise ValueError('Visual output cannot contain source inputs')
    if output.exists() and any(output.iterdir()):
        raise FileExistsError('Visual output must be fresh')
    if resume_from:
        _check_path(Path(resume_from))
    previous = Path(resume_from).resolve() if resume_from else None
    if previous and (output == previous or output in previous.parents or previous in output.parents):
        raise ValueError('Visual resume requires fresh non-overlapping output')
    # No provider initialization on denied/live paths; even an API key cannot enable them.
    permitted = config.mode in (Mode.MOCK, Mode.LIVE) and authorization is not None and all(
        authorized(s,config,authorization) is None for s in selections)
    from .gemini import LiveGeminiAdapter, LiveFactory
    if provider is not None and (config.mode != Mode.MOCK or not isinstance(provider, MockProvider)):
        raise ValueError('Only offline mock fixtures may be injected')
    ready = verification_ready or standalone is True
    active = None
    if permitted and ready:
        active = (LiveGeminiAdapter(str(pdf),config,authorization,authorization.coordinate_contract_version)
                  if config.mode==Mode.LIVE else provider or MockProvider())
    policy = {'schema':'TRACE_C_VISUAL_POLICY_V1', 'source_sha256':sha256_file(pdf),
              'source_observations_sha256':hashlib.sha256(canonical(tokens).encode()).hexdigest(),
              'config':asdict(config), 'authorization':asdict(authorization) if authorization else None,
              'selections':[s.manifest() for s in selections], 'input_binding':input_binding,
              'verification_ready':verification_ready, 'schema_contract':RESPONSE_SCHEMA,
              'standalone_diagnostic':standalone is True,
              'rules':{p.name:sha256_file(p) for p in sorted(Path(__file__).parent.glob('*.py'))},
              'provider_binding':active.binding() if active else None}
    store = Checkpoints(output/'checkpoints', policy, resume=previous/'checkpoints' if previous else None)
    saved = store.load('visual-progress')
    pilot_saved = pilot_store.load('pilot-progress') if pilot_store else None
    ledger = Ledger(config.limits, pilot_saved['ledger'] if pilot_saved else saved['ledger'] if saved else None)
    budget = RunBudget(RoutingPolicy(max_seconds=max(.001,ledger.remaining),
        region_seconds=config.limits.timeout_seconds, max_memory_mb=config.limits.memory_mb))
    results, completed = [], []
    unavailable = pilot_saved.get('unavailable') if pilot_saved else saved.get('unavailable') if saved else None
    def journal(state):
        if pilot_store:
            pilot_store.save('pilot-progress', {'state':state, 'ledger':ledger.snapshot(),
                             'unavailable':unavailable}, reusable=True)
        store.save('visual-progress', {'state':state, 'completed':completed, 'ledger':ledger.snapshot(),
                   'unavailable':unavailable}, reusable=True)
    journal('INCOMPLETE')
    try:
        for selection in selections:
            check_inputs(input_binding)
            key = selection.manifest()['selection_id']
            denied = authorized(selection, config, authorization)
            if denied:
                result = decision(selection, Status.NOT_AUTHORIZED if denied=='NOT_AUTHORIZED' else Status.PROVIDER_ERROR, denied, proposals=[])
            elif not ready:
                result = decision(selection, Status.DEFERRED, 'MANDATORY_VERIFICATION_INCOMPLETE', proposals=[])
            elif unavailable and store.load(key) is None:
                result = decision(selection, Status.PROVIDER_ERROR, 'PROVIDER_UNAVAILABLE_'+unavailable, proposals=[])
            else:
                cached = store.load(key)
                request, reply, admission_id = None, None, None
                metadata, validation_started = None, None
                worker_started = False
                operation_started = time.monotonic()
                try:
                    if cached:
                        # Re-render/hash/check source and reconstruct proposals before reuse.
                        request = prepare_request(selection,pdf,tokens,output/'crop_cache',config,authorization,budget)
                        try:
                            expected = validated_result(selection,request,cached['raw'],config.limits,cached.get('provider_metadata'))
                        except (InvalidResponse,KeyError,TypeError):
                            raise CheckpointError('Visual cached response invalid') from None
                        if canonical(cached) != canonical(expected):
                            raise CheckpointError('Visual checkpoint differs from validated source/proposals')
                        result = cached
                    else:
                        if ledger.remaining <= 0:
                            raise BudgetExceeded('EXECUTION_TIME_BUDGET_EXHAUSTED')
                        budget.policy = RoutingPolicy(max_seconds=max(.001,ledger.remaining),
                            region_seconds=config.limits.timeout_seconds, max_memory_mb=config.limits.memory_mb)
                        budget.started = time.monotonic()
                        for attempt in range(config.limits.retries+1):
                            ledger.reserve(selection)
                            admission_id = identifier('visual-admission-', {
                                'pilot_id': getattr(authorization, 'pilot_id', None),
                                'source': policy['source_sha256'], 'ordinal': len(ledger.saved['attempts'])})
                            journal('INCOMPLETE')  # Admit durably before executing; errors consume a request.
                            if attempt==0:
                                request = prepare_request(selection,pdf,tokens,output/'crop_cache',config,authorization,budget)
                            budget.policy = RoutingPolicy(max_seconds=max(.001,ledger.remaining),
                                region_seconds=config.limits.timeout_seconds, max_memory_mb=config.limits.memory_mb)
                            budget.started = time.monotonic()
                            worker_started = True
                            reply, _ = bounded_call(LiveFactory(active) if config.mode==Mode.LIVE else OfflineFactory(active),'interpret',(request,),
                                {'attempt':attempt, 'limits':config.limits},budget)
                            if reply['ok']:
                                break
                            if reply['code'] not in ('RATE_LIMIT','TIMEOUT','TRANSPORT') or attempt==config.limits.retries:
                                break
                            delay = max(reply['retry_after'], .05*(2**attempt)+random.uniform(0,.025))
                            if delay >= ledger.remaining:
                                raise BudgetExceeded('RETRY_TIME_BUDGET_EXHAUSTED')
                            time.sleep(delay)
                        validate_request(request,pdf,config)
                        if not reply['ok']:
                            if reply['code'] in ('QUOTA','AUTHENTICATION'):
                                unavailable = reply['code']
                            result = decision(selection, Status.PROVIDER_ERROR, reply['code'], proposals=[], request=request.manifest)
                            if config.mode == Mode.LIVE and reply.get('failure_diagnostics') is not None:
                                result['failure_diagnostics'] = validate_diagnostic({
                                    **reply['failure_diagnostics'], 'admission_id': admission_id})
                        else:
                            metadata = validated_metadata({k:v for k,v in reply['reply'].items() if k!='raw'}) if config.mode==Mode.LIVE else None
                            validation_started = time.monotonic()
                            result = validated_result(selection,request,reply['reply']['raw'],config.limits,metadata)
                except CheckpointError:
                    raise
                except InvalidResponse as error:
                    result = decision(selection, Status.PROVIDER_ERROR, str(error), proposals=[])
                    if config.mode == Mode.LIVE:
                        if metadata is not None:
                            if hasattr(error, 'provider_coordinates'):
                                metadata = validated_metadata({**metadata, 'coordinate_records': error.provider_coordinates})
                            result['provider_metadata'] = metadata
                            result['usage'] = metadata['usage']
                        result['failure_diagnostics'] = failure_diagnostic(config.model, 'LOCAL_VALIDATION',
                            error=error, elapsed=time.monotonic()-operation_started,
                            request_id=request.request_id if request else None, validation=str(error),
                            http_status=metadata.get('http_status') if metadata is not None else None,
                            request_transmitted=True, response_received=True,
                            coordinates=error.coordinate_failure,
                            local_validation_seconds=time.monotonic()-validation_started if validation_started is not None else None)
                        result['failure_diagnostics']['admission_id'] = admission_id
                except BudgetExceeded as error:
                    code = str(error)
                    reason = {'REGION_TIMEOUT':'TIMEOUT', 'MEMORY_BUDGET_EXHAUSTED':'MEMORY',
                              'LOCAL_RATE_LIMIT':'LOCAL_RATE_LIMIT'}.get(code,'RESOURCE_OR_REQUEST_LIMIT')
                    result = decision(selection, Status.BUDGET_EXHAUSTED, reason, proposals=[])
                    if config.mode == Mode.LIVE:
                        result['failure_diagnostics'] = failure_diagnostic(config.model,
                            'WORKER_LIMIT' if worker_started else 'REQUEST_PREPARATION', error=error,
                            elapsed=time.monotonic()-operation_started,
                            request_id=request.request_id if request else None,
                            request_transmitted=None if worker_started else False,
                            response_received=None if worker_started else False)
                        result['failure_diagnostics']['admission_id'] = admission_id
                except ValueError as error:
                    code=str(error)
                    if code in ('VISUAL_PIXEL_BUDGET_EXHAUSTED','VISUAL_IMAGE_BYTE_BUDGET_EXHAUSTED','VISUAL_INPUT_BUDGET_EXHAUSTED'):
                        result = decision(selection,Status.BUDGET_EXHAUSTED,code,proposals=[])
                    else:
                        result = decision(selection,Status.PROVIDER_ERROR,'SOURCE_OR_REQUEST_INVALID',proposals=[])
                    if config.mode == Mode.LIVE:
                        result['failure_diagnostics'] = failure_diagnostic(config.model, 'REQUEST_PREPARATION',
                            error=error, elapsed=time.monotonic()-operation_started,
                            request_id=request.request_id if request else None,
                            request_transmitted=None if worker_started else False,
                            response_received=None if worker_started else False)
                        result['failure_diagnostics']['admission_id'] = admission_id
                except (OSError, KeyError, TypeError, RuntimeError) as error:
                    result = decision(selection, Status.PROVIDER_ERROR, 'SOURCE_OR_REQUEST_INVALID', proposals=[])
                    if config.mode == Mode.LIVE:
                        result['failure_diagnostics'] = failure_diagnostic(config.model,
                            'PROVIDER_CALL' if worker_started else 'REQUEST_PREPARATION', error=error,
                            elapsed=time.monotonic()-operation_started,
                            request_id=request.request_id if request else None,
                            request_transmitted=None if worker_started else False,
                            response_received=None if worker_started else False)
                        result['failure_diagnostics']['admission_id'] = admission_id
            if 'failure_diagnostics' in result:
                validate_diagnostic(result['failure_diagnostics'])
            if 'provider_metadata' in result:
                validated_metadata(result['provider_metadata'])
            reusable = 'raw' in result
            store.save(key, result, reusable=reusable)
            results.append(result)
            completed.append(key)
            journal('INCOMPLETE')
        if sha256_file(pdf) != policy['source_sha256']:
            raise CheckpointError('Visual source changed during execution')
        check_inputs(input_binding)
        manifests = [{k:v for k,v in r.items() if k not in ('proposals','raw')} for r in results]
        proposals = [p for r in results for p in r['proposals']]
        # Admissions are an upper bound: failure during render may precede actual HTTP.
        cloud_admissions = len(ledger.saved['attempts']) if config.mode==Mode.LIVE else 0
        diagnostics = {'status_counts':dict(Counter(r['status'] for r in results)),
            'proposal_count':len(proposals), 'omitted_selection_count':omitted_selections,
            'ledger':ledger.snapshot(), 'cloud_requests':cloud_admissions, 'cloud_request_count_kind':'ADMITTED_UPPER_BOUND',
            'provider_responses_received':sum('provider_metadata' in r for r in results), 'confirmed_evidence_added':0,
            'provider_failure_stages':dict(Counter(r['failure_diagnostics']['failure_stage']
                for r in results if 'failure_diagnostics' in r)),
            'peak_worker_rss_bytes':budget.peak_worker_rss,
            'engineering_completeness_verified':False, 'optional_after_mandatory_verification':not standalone,
            'standalone_diagnostic':standalone is True, 'mandatory_ocr_verification_claimed':False}
        for name, content in ((FILES[0], ''.join(canonical(r)+'\n' for r in manifests)),
                              (FILES[1], ''.join(canonical(p)+'\n' for p in proposals)),
                              (FILES[2], canonical(diagnostics)+'\n')):
            _durable_write(output/name, content)
        summary = {'schema_version':1, 'policy':policy, 'cloud_requests':cloud_admissions,
                   'outputs_sha256':{n:sha256_file(output/n) for n in FILES[:3]},
                   'status':('COMPLETE_FOR_SELECTED_LIVE_REQUESTS' if config.mode==Mode.LIVE else 'COMPLETE_FOR_SELECTED_MOCK_REQUESTS') if all('raw' in r for r in results) and not omitted_selections else 'INCOMPLETE',
                   'engineering_verified':False, 'comparison_ready':False}
        summary['summary_sha256'] = hashlib.sha256(canonical(summary).encode()).hexdigest()
        _durable_write(output/FILES[3], canonical(summary)+'\n')
        journal('COMPLETE' if summary['status']!='INCOMPLETE' else 'INCOMPLETE')
        return summary
    except BaseException:
        journal('INTERRUPTED')
        raise


def validate_export(output, *, pdf, tokens, config, authorization=None):
    """Check independent artifacts against caller-supplied authoritative inputs.

    Local export validation never initializes a provider or makes inference calls.
    Existing pipeline loaders must validate the inputs before calling this helper.
    """
    output=Path(output)
    _check_path(output)
    try:
        summary=json.loads((output/FILES[3]).read_text())
        digest=summary.pop('summary_sha256')
        if digest != hashlib.sha256(canonical(summary).encode()).hexdigest():
            raise ValueError('Visual summary integrity mismatch')
        policy=summary['policy']
        check_inputs(policy['input_binding'])
        if canonical(policy['config']) != canonical(asdict(config)) or policy['source_sha256'] != sha256_file(Path(pdf)):
            raise ValueError('Visual export source/configuration changed')
        if policy['source_observations_sha256'] != hashlib.sha256(canonical(tokens).encode()).hexdigest():
            raise ValueError('Visual export observations changed')
        if canonical(policy['authorization']) != canonical(asdict(authorization) if authorization else None):
            raise ValueError('Visual authorization changed')
        if policy['rules'] != {p.name:sha256_file(p) for p in sorted(Path(__file__).parent.glob('*.py'))}:
            raise ValueError('Visual rules changed')
        for name in FILES[:3]:
            _check_path(output/name)
            if sha256_file(output/name) != summary['outputs_sha256'][name]:
                raise ValueError('Visual artifact integrity mismatch')
        store=Checkpoints(output/'unused',policy,resume=output/'checkpoints')
        store.load('visual-progress')
        manifests=[]; proposals=[]
        token_map={t['token_id']:t for t in tokens}
        for selected in policy['selections']:
            cached=store.load(selected['selection_id'])
            if cached is None:
                # Failed/deferred results are not reusable; check their durable
                # envelopes, including binding, without treating them as success.
                path=store.path(output/'checkpoints',selected['selection_id'])
                payload=json.loads(path.read_text())
                body=payload['body']
                if payload['sha256'] != hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest():
                    raise ValueError('Visual failure checkpoint integrity mismatch')
                cached=body['result']
            if (cached.get('status') not in {s.value for s in Status}
                    or cached.get('comparison_ready') is not False or cached.get('engineering_verified') is not False
                    or cached.get('evidence_status') != 'VISUAL_PROPOSAL_ONLY'
                    or canonical(cached['selection']) != canonical(selected)):
                raise ValueError('Visual checkpoint has invalid proposal-only state')
            if 'raw' in cached:
                manifest=cached['request']
                image_paths=list((output/'crop_cache').rglob(manifest['render']['image_file']))
                if len(image_paths)!=1:
                    raise ValueError('Visual crop missing or ambiguous')
                refs=tuple(token_map[ref] for ref in sorted(manifest['selection']['token_ids']))
                request=Request(manifest,str(image_paths[0]),manifest['render'],refs)
                validate_request(request,pdf,config)
                selection_data=dict(selected);selection_data.pop('selection_id')
                selection=Selection(**selection_data)
                expected=validated_result(selection,request,cached['raw'],config.limits,cached.get('provider_metadata'))
                if canonical(expected)!=canonical(cached):
                    raise ValueError('Visual proposals differ from validated response')
                proposals.extend(expected['proposals'])
            if 'failure_diagnostics' in cached:
                validate_diagnostic(cached['failure_diagnostics'])
            if 'provider_metadata' in cached:
                validated_metadata(cached['provider_metadata'])
            manifests.append({k:v for k,v in cached.items() if k not in ('proposals','raw')})
        if (output/FILES[0]).read_text() != ''.join(canonical(m)+'\n' for m in manifests) or (output/FILES[1]).read_text() != ''.join(canonical(p)+'\n' for p in proposals):
            raise ValueError('Visual artifacts differ from durable decisions')
        return {'valid':True,'cloud_requests':summary['cloud_requests'],'confirmed_evidence_added':0}
    except (OSError,ValueError,KeyError,TypeError) as error:
        raise ValueError('Visual export missing, corrupt or incompatible') from None


def emit_visual(input_dir, output, *, workspace, config=Config(), authorization=None, allow_holdout=False, resume_from=None):
    if config.mode == Mode.DISABLED:
        return {'status':'DISABLED', 'cloud_requests':0}
    input_dir, workspace = Path(input_dir).resolve(), Path(workspace).resolve()
    prepared = prepare_context(input_dir,workspace=workspace,allow_holdout=allow_holdout)
    summary = json.loads((input_dir/'ocr_run_summary.json').read_text())
    prepared['source'] = summary['pair']['structural']
    import pymupdf as fitz
    with fitz.open(workspace/prepared['source']['source_path']) as doc:
        prepared['rotations'] = {i+1:page.rotation for i,page in enumerate(doc)}
    contexts = []
    context_dir = input_dir/'context'
    if context_dir.exists():
        validate_context(context_dir)
        contexts = [json.loads(l) for l in (context_dir/'structural_context.jsonl').read_text().splitlines()]
        for path in context_dir.glob('structural_context*'):
            prepared['binding'].add(path,sha256_file(path))
    routes = []
    if summary['settings'].get('routing'):
        for page in prepared['pages']:
            routes.append(read_artifact(input_dir/'ocr_stages/routing'/f"page-{page['page']}.json")['plan'])
    tokens = [t for ts in prepared['tokens'].values() for t in ts]
    comparisons_path = input_dir/'ocr_stages/secondary/ocr_comparisons.jsonl'
    comparisons = [json.loads(l) for l in comparisons_path.read_text().splitlines()] if comparisons_path.is_file() else []
    selections, omitted = select_requests(prepared,contexts,routes,padding=config.padding_points,
        max_selections=config.limits.per_run*2)
    for path in prepared['binding'].artifacts:
        if Path(output).resolve() == Path(path) or Path(output).resolve() in Path(path).parents:
            raise ValueError('Visual output cannot overwrite extraction inputs')
    prepared['binding'].check()
    result = execute(selections,output,pdf=workspace/prepared['source']['source_path'],tokens=tokens,config=config,
        authorization=authorization,input_binding=prepared['policy'],
        verification_ready=verification_complete(tokens,comparisons),resume_from=resume_from,omitted_selections=omitted)
    prepared['binding'].check()
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--workspace',type=Path,default=Path.cwd())
    parser.add_argument('--mode',choices=('DISABLED','MOCK'),default='DISABLED')
    parser.add_argument('--model',default='offline-fixture-v1')
    parser.add_argument('--authorization',type=Path)
    parser.add_argument('--limits',type=Path,help='Local JSON object with explicit Limits fields')
    parser.add_argument('--resume-from',type=Path)
    parser.add_argument('--allow-holdout',action='store_true',help='Local source permission only; never cloud approval')
    args = parser.parse_args(argv)
    try:
        limits = Limits(**json.loads(args.limits.read_text())) if args.limits else Limits()
        authorization = None
        if args.authorization:
            value = json.loads(args.authorization.read_text())
            value['limits'] = Limits(**value['limits'])
            authorization = Authorization(**value)
        result = emit_visual(args.run,args.output,workspace=args.workspace,
            config=Config(mode=Mode(args.mode),model=args.model,limits=limits),authorization=authorization,
            allow_holdout=args.allow_holdout,resume_from=args.resume_from)
    except (ValueError,OSError,KeyError,TypeError):
        parser.exit(1,'Visual export failed: invalid configuration/source/artifact; existing extraction preserved.\n')
    print(canonical(result))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
