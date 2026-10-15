"""Deterministic source-only relevance, not extraction confirmation or matching."""
from dataclasses import dataclass,asdict
import re

from src.demo.contracts import DemoError,digest
from src.evidence.rules import observations

RANKING_VERSION='source-relevance-v1'
NUMBER=re.compile(r'(?<![\w.])\d+(?:[,.]\d+)*(?!\w)')
UNIT=re.compile(r'(?<!\w)(?:psf|psi|ksi|kpa|mpa|pcf|inches|inch|feet|foot|ft|mm|cm|kn|kip|g)(?!\w)|%|["″′]',re.I)
QUALIFIER=re.compile(r'\b(?:minimum|maximum|allowable|not less than|at least|shall|must)\b',re.I)
CONDITION=re.compile(r'\b(?:if|unless|except|provided|when|where|prior to|whichever|below|into)\b',re.I)
SCOPE=re.compile(r'\b(?:retaining walls?|continuous footings?|pad footings?|spread footings?|foundations?|subgrade|disturbed soil|engineered fill|concrete|reinforcement)\b',re.I)


@dataclass(frozen=True)
class CurationConfig:
    max_samples:int=5
    candidates_per_role:int=32
    max_pixels:int=4_000_000
    max_image_bytes:int=8_000_000
    padding_points:float=12
    continuation_gap:float=14
    max_context_blocks:int=20
    max_vector_paths:int=1200
    max_native_tokens:int=5000
    max_seconds:int=180
    minimum_score:int=42
    dpi:int=300

    def __post_init__(self):
        if (type(self.max_samples) is not int or not 3<=self.max_samples<=5 or
            type(self.candidates_per_role) is not int or not 1<=self.candidates_per_role<=64 or
            not 1<=self.max_pixels<=16_000_000 or not 1<=self.max_image_bytes<=16_000_000 or
            not 0<=self.padding_points<=48 or not 0<=self.continuation_gap<=24 or
            not 1<=self.max_context_blocks<=32 or not 1<=self.max_vector_paths<=3000 or
            not 1<=self.max_native_tokens<=10000 or not 1<=self.max_seconds<=600 or
            not 0<=self.minimum_score<=100 or self.dpi!=300):raise DemoError('INVALID_CURATION_CONFIG')
        # Reject NaN, infinity and unusual non-JSON configuration values.
        digest(asdict(self))


def rank_text(text,concepts):
    proposals={}
    for concept in sorted(set(concepts)):
        for o in observations(text,concept):
            if o['raw_unit'] and not o['kind'].endswith('_reference'):
                proposals[(o['start'],o['end'],o['kind'])]=o
    explicit=list(proposals.values())
    units=[{'text':m.group(),'span':list(m.span())} for m in UNIT.finditer(text)]
    numeric=[m.group() for m in NUMBER.finditer(text)]
    qualifiers=[{'text':m.group(),'span':list(m.span())} for m in QUALIFIER.finditer(text)]
    conditions=[{'text':m.group(),'span':list(m.span())} for m in CONDITION.finditer(text)]
    scope=[{'text':m.group(),'span':list(m.span())} for m in SCOPE.finditer(text)]
    rejected=[]; reasons=[]; components={}
    if explicit:
        components['explicit_parameter_quantity']=40;reasons.append('EXISTING_RULE_QUANTITY_SYNTAX_NOT_CONFIRMATION')
        components['parameter_diversity']=min(12,4*len({o['kind'] for o in explicit}))
    elif numeric and units and qualifiers and scope:
        components['potential_labelled_quantity']=20;reasons.append('UNIT_LABEL_AND_NUMBER_PRESENT_ASSOCIATION_UNVERIFIED')
    else:rejected.append('NO_SOURCE_SUPPORTED_PARAMETER_QUANTITY')
    if units:components['explicit_unit_text']=12
    else:rejected.append('EXPLICIT_UNIT_MISSING')
    if qualifiers:components['qualifier']=8
    if conditions:components['conditions_visible']=6
    if scope:components['literal_scope']=4
    if any(o['reason']=='NON_DESIGN_LABORATORY_CONTEXT' for o in explicit):
        rejected.append('LABORATORY_SCOPE_NOT_DEMO_REQUIREMENT');components['laboratory_penalty']=-70
    if re.search(r'\b(?:sheet index|drawing index|table of contents)\b',text,re.I) and not explicit:
        rejected.append('INDEX_OR_REFERENCE_ONLY')
    if not explicit and not (numeric and units and qualifiers and scope):components['mention_only_penalty']=-30
    if not rejected:reasons.append('GEOMETRY_AND_CONTEXT_STILL_REQUIRE_VALIDATION')
    return {'version':RANKING_VERSION,'score':max(0,min(100,sum(components.values()))),
        'components':components,'reasons':reasons,'rejection_reasons':sorted(set(rejected)),
        'rule_proposals':explicit,'unit_observations':units,'qualifiers':qualifiers,'conditions':conditions,
        'scope_cues':scope,'evidence_status':'PREPARATION_ONLY_NOT_EXTRACTED'}


def choose(pool,config,visual=None):
    """One side per source role/dataset; no equal-value or cross-source scoring."""
    result=[];remaining=list(pool)
    # Keep one table demonstration if a complete source grid is available.
    tables=[c for c in remaining if c['context']['layout_extent']=='FULL_VECTOR_GRID_VISIBLE']
    if tables:
        first=min(tables,key=lambda c:(-c['ranking']['score'],c['dataset_id'],c['key']))
        result.append(first);remaining.remove(first)
    reserve=1 if visual else 0
    keys=sorted({(p['dataset_id'],p['role']) for p in pool})
    for key in keys:
        if len(result)>=config.max_samples-reserve:break
        if any((r['dataset_id'],r['role'])==key for r in result):continue
        options=[p for p in remaining if (p['dataset_id'],p['role'])==key]
        if options:
            best=min(options,key=lambda c:(-c['ranking']['score'],c['key']))
            result.append(best);remaining.remove(best)
    while remaining and len(result)<config.max_samples-reserve:
        best=min(remaining,key=lambda c:(-c['ranking']['score'],c['key']))
        result.append(best);remaining.remove(best)
    if visual and len(result)<config.max_samples:result.append(visual)
    return result
