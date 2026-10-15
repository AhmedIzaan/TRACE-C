"""Explicit curated adapter; original manifests and legacy registry stay immutable."""
from pathlib import Path
import struct

from src.demo.contracts import checked,load_json,unseal,DemoError,digest,box_ok,inside
from src.demo.samples import source_check,page_tokens
from src.demo.registry import Registry as LegacyRegistry
from src.demo_library.campaign import validate,binding,ARTIFACT
from src.ocr.rendering import sha256_file,RenderMetadata


class CuratedRegistry:
    def __init__(self,root,workspace):
        self.root=Path(root).absolute();self.workspace=Path(workspace).resolve()
        validate(self.root,workspace=self.workspace,independent=True)
        self.campaign_hash=sha256_file(checked(self.root,'campaign.json'))
        self.datasets={};self.samples={}
        for path in sorted(self.root.glob('*/manifest.json')):
            m=load_json(path);unseal(m)
            if m['artifact_type']!=ARTIFACT:raise DemoError('CURATED_VERSION_UNSUPPORTED')
            self.datasets[m['dataset_id']]=(path,m['integrity_sha256'])
            for sample in m['samples']:
                if sample['sample_id'] in self.samples:raise DemoError('DUPLICATE_SAMPLE')
                self.samples[sample['sample_id']]=m['dataset_id']

    def dataset(self,name):
        if name not in self.datasets:raise DemoError('UNKNOWN_DATASET')
        if sha256_file(checked(self.root,'campaign.json'))!=self.campaign_hash:raise DemoError('CAMPAIGN_CHANGED')
        path,h=self.datasets[name];m=load_json(checked(path.parent,path.name));unseal(m)
        if m['integrity_sha256']!=h or m['preparation_binding']!=binding():raise DemoError('PREPARATION_CHANGED')
        for rel,h in m['input_bindings'].items():
            if sha256_file(checked(self.workspace,rel))!=h:raise DemoError('PREPARATION_INPUT_CHANGED')
        for source in m['sources'].values():source_check(self.workspace,source)
        for sample in m['samples']:
            for role,side in sample['sides'].items():validate_side(path,m,sample,role,self.workspace)
        return path,m

    def sample(self,sample_id):
        if sample_id not in self.samples:raise DemoError('UNKNOWN_SAMPLE')
        path,m=self.dataset(self.samples[sample_id])
        return path,m,next(s for s in m['samples'] if s['sample_id']==sample_id)

    def preview(self,sample_id,role):
        path,m,s=self.sample(sample_id)
        if role not in s['sides']:raise DemoError('SIDE_UNAVAILABLE')
        side=s['sides'][role];p=checked(path.parent,side['png_path'])
        return p.read_bytes(),side['png_sha256']


def validate_side(path,m,sample,role,workspace):
    side=sample['sides'][role];source=m['sources'][role]
    if side['source']!=source or source['role']!=role:raise DemoError('SOURCE_ROLE_CHANGED')
    pdf=source_check(workspace,source);tokens,meta=page_tokens(pdf,source,side['page_number'])
    if meta!=side['page']:raise DemoError('SOURCE_PAGE_CHANGED')
    box=side['context']['crop_bbox_pdf'];box_ok(box,meta['page_width_points'],meta['page_height_points'])
    expected=sorted(t.token_id for t in tokens if inside(t.bbox_pdf,box))
    if expected!=side['context']['context_token_ids']:raise DemoError('NATIVE_OBSERVATIONS_CHANGED')
    image=checked(Path(path).parent,side['png_path']);render=RenderMetadata.from_dict(side['render'])
    if (sha256_file(image)!=side['png_sha256'] or render.image_sha256!=side['png_sha256'] or
        render.document_sha256!=source['document_sha256'] or render.clip_bbox_pdf!=tuple(box) or
        render.pixel_width*render.pixel_height>m['config']['max_pixels'] or image.stat().st_size>m['config']['max_image_bytes']):
        raise DemoError('SOURCE_CROP_CHANGED')
    with image.open('rb') as f:header=f.read(24)
    if len(header)!=24 or header[:8]!=b'\x89PNG\r\n\x1a\n' or struct.unpack('>II',header[16:24])!=(render.pixel_width,render.pixel_height):raise DemoError('PNG_GEOMETRY_CHANGED')
    return pdf,image,render
