"""Server-owned manifest registry. Browser inputs never become filesystem paths."""
from pathlib import Path
from .contracts import DemoError, load_json, checked, validate_manifest_shape, code_binding
from .samples import source_check
from src.ocr.rendering import sha256_file
from .samples import validate_dataset, validate_side


class Registry:
    def __init__(self,root,workspace):
        self.root=Path(root).absolute();self.workspace=Path(workspace).resolve()
        if any(p.is_symlink() for p in (self.root,*self.root.parents)):raise DemoError('SYMLINK_PATH')
        self.datasets={};self.samples={}
        for path in sorted(self.root.glob('*/manifest.json')):
            m=validate_dataset(path,workspace=self.workspace,independent=True)
            if path.parent.name!=m['dataset_id'] or m['dataset_id'] in self.datasets:raise DemoError('DUPLICATE_DATASET')
            self.datasets[m['dataset_id']]=(path,m['integrity_sha256'])
            for s in m['samples']:
                if s['sample_id'] in self.samples:raise DemoError('DUPLICATE_SAMPLE')
                self.samples[s['sample_id']]=m['dataset_id']

    def dataset(self,name):
        if name not in self.datasets:raise DemoError('UNKNOWN_DATASET')
        path,h=self.datasets[name]
        m=load_json(checked(path.parent,path.name));validate_manifest_shape(m)
        if m['integrity_sha256']!=h:raise DemoError('MANIFEST_CHANGED_RESTART_REQUIRED')
        # Startup already reconstructed every crop independently. Unchanged source,
        # code and artifact digests retain that attestation without re-parsing all pages.
        if m['preparation_binding']!=code_binding():raise DemoError('PREPARATION_CODE_CHANGED')
        for rel,expected in m['input_bindings'].items():
            if sha256_file(checked(self.workspace,rel))!=expected:raise DemoError('PREPARATION_INPUT_CHANGED')
        for source in m['sources'].values():source_check(self.workspace,source)
        for sample in m['samples']:
            for side in sample['sides'].values():
                if sha256_file(checked(path.parent,side['png_path']))!=side['png_sha256']:raise DemoError('IMAGE_HASH_OR_DIMENSION_MISMATCH')
        return path,m

    def sample(self,identifier):
        if identifier not in self.samples:raise DemoError('UNKNOWN_SAMPLE')
        path,m=self.dataset(self.samples[identifier])
        return path,m,next(s for s in m['samples'] if s['sample_id']==identifier)

    def preview(self,identifier,role):
        path,m,s=self.sample(identifier)
        if role not in s['sides']:raise DemoError('SIDE_UNAVAILABLE')
        image=validate_side(m,s['sides'][role],role,path.parent,self.workspace)
        return image.read_bytes(),s['sides'][role]['png_sha256']
