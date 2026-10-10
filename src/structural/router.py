"""Explicit opt-in structural routing; independent readers remain authoritative."""
from dataclasses import asdict, dataclass
import math
import time

from .diagnostics import identity


@dataclass(frozen=True)
class RoutingPolicy:
    max_regions: int = 32
    max_profile_items: int = 2048
    max_render_pixels: int = 16_000_000
    max_crop_pixels: int = 4_194_304
    max_total_pixels: int = 32_000_000
    max_seconds: float = 900
    region_seconds: float = 180
    max_memory_mb: int = 4096
    context_padding_points: float = 18
    full_page_fallback: bool = True
    fallback_fraction: float = .70

    def __post_init__(self):
        for field in ('max_regions','max_profile_items','max_render_pixels','max_crop_pixels',
                      'max_total_pixels','max_memory_mb'):
            if not isinstance(getattr(self,field),int) or getattr(self,field) <= 0:
                raise ValueError(field+' must be a positive integer')
        for field in ('max_seconds','region_seconds','context_padding_points','fallback_fraction'):
            if not math.isfinite(getattr(self,field)) or getattr(self,field) < 0:
                raise ValueError('Invalid '+field)
        if not self.max_seconds or not self.region_seconds or not 0 < self.fallback_fraction <= 1:
            raise ValueError('Invalid time/fallback limits')

    @property
    def policy_id(self):
        return identity('routing-policy-',asdict(self))


class BudgetExceeded(RuntimeError):
    pass


class RunBudget:
    def __init__(self, policy):
        self.policy=policy
        self.started=time.monotonic()
        self.calls=self.inference_calls=self.inference_pixels=self.pixels=self.rendered_pixels=self.peak_worker_rss=0

    def reserve(self, pixels, *, kind="OCR"):
        if self.calls >= self.policy.max_regions:
            raise BudgetExceeded('REGION_COUNT_BUDGET_EXHAUSTED')
        if pixels > self.policy.max_crop_pixels or self.pixels+self.rendered_pixels+pixels > self.policy.max_total_pixels:
            raise BudgetExceeded('PIXEL_BUDGET_EXHAUSTED')
        if self.remaining <= 0:
            raise BudgetExceeded('RUNTIME_BUDGET_EXHAUSTED')
        self.calls+=1
        if kind=="OCR":
            self.inference_calls+=1
            self.inference_pixels+=pixels
        self.pixels+=pixels

    @property
    def remaining(self):
        return self.policy.max_seconds-(time.monotonic()-self.started)

    def snapshot(self):
        return {'processing_attempts':self.calls,'inference_attempts':self.inference_calls,'inference_pixels':self.inference_pixels,'processing_pixels':self.pixels,
                'rendered_pixels':self.rendered_pixels,'peak_worker_rss_bytes':self.peak_worker_rss,
                'wall_seconds':time.monotonic()-self.started,'limits':asdict(self.policy)}


def route_page(profile, policy, *, force=False, permitted=True):
    regions=[]
    for region in profile['regions']:
        r={**region,'methods':[],'processing_status':'PENDING','attempts':[]}
        origin=r['origin']
        if origin=='NATIVE_LAYOUT':
            r['methods']=['NATIVE_TEXT'] if profile['native_text_reliable'] else ['DEFERRED_REVIEW']
        elif origin=='VECTOR_GRID':
            r['methods']=['TABLE_TOPOLOGY']
        elif origin=='RASTER_GAP':
            r['methods']=['PRIMARY_OCR','SECONDARY_OCR']
        else:
            r['methods']=['DEFERRED_REVIEW']
        regions.append(r)
    targets=[r for r in regions if 'PRIMARY_OCR' in r['methods']]
    fraction=sum((r['bbox_pdf'][2]-r['bbox_pdf'][0])*(r['bbox_pdf'][3]-r['bbox_pdf'][1])
                 for r in targets)/(profile['page_width_points']*profile['page_height_points'])
    unknown_fallback=not targets and not profile['native_text_reliable'] and not any(
        r['origin']=='VECTOR_GEOMETRY' or r['signals'].get('blank_candidate') for r in regions)
    fallback=permitted and policy.full_page_fallback and (force or fraction>=policy.fallback_fraction or unknown_fallback)
    reason='EXPLICIT_PAGE_SELECTION' if force else 'TARGETED_COVERAGE_INSUFFICIENT' if unknown_fallback else 'RASTER_DOMINATES_PAGE'
    if fallback:
        from .profiler import polygon
        box=[0,0,profile['page_width_points'],profile['page_height_points']]
        r={'source':profile['source'],'bbox_pdf':box,'polygon_pdf':polygon(box),'region_type':'UNKNOWN',
           'origin':'FULL_PAGE_FALLBACK','signals':{'text_presence_verified':False},'reason_codes':[reason],
           'methods':['PRIMARY_OCR','SECONDARY_OCR'],'processing_status':'PENDING','attempts':[]}
        r['region_id']=identity('region-fallback-',r)
        for target in targets:
            target['methods']=['DEFERRED_REVIEW']
            target['reason_codes']=target['reason_codes']+['COVERED_BY_FULL_PAGE_ATTEMPT']
        regions.append(r)
    for r in regions:
        if not permitted and 'PRIMARY_OCR' in r['methods']:
            r['methods']=['DEFERRED_REVIEW']
            r['reason_codes']=r['reason_codes']+['PAGE_NOT_AUTHORIZED_OR_SELECTED']
        if r['methods']==['DEFERRED_REVIEW']:
            r['processing_status']='DEFERRED'
    return {'schema_version':1,'artifact_type':'TRACE_C_STRUCTURAL_ROUTING_V1',
            'profile':profile,'policy':asdict(policy),'policy_id':policy.policy_id,
            'regions':regions,'full_page_fallback':fallback,
            'engineering_completeness_verified':False}
