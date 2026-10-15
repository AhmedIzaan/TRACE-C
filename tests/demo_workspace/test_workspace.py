"""Display and read-only replay regressions; synthetic documents, no inference."""
from pathlib import Path
import json, tempfile, unittest
from unittest.mock import patch
import pymupdf as fitz
from fastapi.testclient import TestClient
from src.demo_workspace.api import create_app
from src.demo_workspace.source_pages import render_overview
from src.demo_workspace.archive import Archive, public
from src.demo_pipeline.admission import CuratedRegistry
from src.demo_pipeline.contracts import Profile
from src.ocr.rendering import sha256_file
from src.demo.contracts import DemoError, load_json, save_json
from tests.demo_pipeline.test_pipeline import fixture, fake_launcher


class PageGeometryTests(unittest.TestCase):
    def test_four_rotations_land_on_the_original_marker(self):
        for rotation in (0,90,180,270):
            with self.subTest(rotation=rotation), tempfile.TemporaryDirectory() as d:
                p=Path(d)/'source.pdf';doc=fitz.open();page=doc.new_page(width=600,height=800)
                box=fitz.Rect(100,200,220,260);page.draw_rect(box,color=(1,0,0),fill=(1,0,0));page.set_rotation(rotation)
                expected=box*page.rotation_matrix;doc.save(p);doc.close()
                meta,image=render_overview(str(p),1,sha256_file(p));pix=fitz.Pixmap(image)
                x=round(expected.x0*meta['scale_x']+expected.width*meta['scale_x']/2)
                y=round(expected.y0*meta['scale_y']+expected.height*meta['scale_y']/2)
                self.assertEqual(pix.pixel(x,y)[:3],(255,0,0));self.assertEqual(meta['rotation'],rotation)
                self.assertLessEqual(meta['pixel_width']*meta['pixel_height'],2_000_000)
    def test_large_sheet_is_downscaled_before_allocation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'large.pdf';doc=fitz.open();doc.new_page(width=2592,height=1728);doc.save(p);doc.close()
            m,_=render_overview(str(p),1,sha256_file(p));self.assertEqual(m['pixel_width'],1600);self.assertLessEqual(m['pixel_height'],1067)
    def test_changed_source_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.pdf';p.write_bytes(b'not a PDF')
            with self.assertRaises(DemoError):render_overview(str(p),1,'0'*64)
    def test_oversized_page_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'large.pdf';doc=fitz.open();doc.new_page(width=200000,height=200);doc.save(p);doc.close()
            with self.assertRaises(DemoError):render_overview(str(p),1,sha256_file(p))
    def test_public_metadata_strips_nested_paths(self):
        self.assertEqual(public({'source_path':'secret','sides':[{'source_pdf':'secret','text':'visible'}]}),{'sides':[{'text':'visible'}]})


class WorkspaceAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);fixture(self.root)
        self.app=create_app(sample_root=self.root/'prepared',job_root=self.root/'jobs',archive_root=self.root/'history',workspace=self.root,launcher=fake_launcher)
        self.client=TestClient(self.app);self.client.__enter__();self.addCleanup(lambda:self.client.__exit__(None,None,None))
        self.sample=next(iter(self.app.state.registry.samples))
    def test_cors_accepts_only_the_two_exact_local_frontend_origins(self):
        for origin in ('http://localhost:3000', 'http://127.0.0.1:3000'):
            with self.subTest(origin=origin):
                r=self.client.options('/api/v1/datasets',headers={
                    'Origin':origin,'Access-Control-Request-Method':'GET',
                    'Access-Control-Request-Headers':'content-type'})
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.headers.get('access-control-allow-origin'),origin)
                r=self.client.get('/api/v1/datasets',headers={'Origin':origin})
                self.assertEqual(r.headers.get('access-control-allow-origin'),origin)
        for origin in ('http://localhost:3001','http://127.0.0.1:3001',
                       'http://localhost.evil.example:3000','https://example.com','null'):
            with self.subTest(origin=origin):
                r=self.client.options('/api/v1/datasets',headers={
                    'Origin':origin,'Access-Control-Request-Method':'GET'})
                self.assertEqual(r.status_code,400)
                self.assertNotIn('access-control-allow-origin',r.headers)
    def test_source_metadata_image_and_hash(self):
        response=self.client.get('/api/v1/samples/'+self.sample+'/source-page');self.assertEqual(response.status_code,200,response.text);m=response.json()
        image=self.client.get(m['image_url']);self.assertEqual(image.status_code,200)
        import hashlib
        self.assertEqual(hashlib.sha256(image.content).hexdigest(),m['image_sha256']);self.assertEqual(m['page_number'],1)
        self.assertLessEqual(m['pixel_width']*m['pixel_height'],2_000_000)
    def test_unknown_and_arbitrary_parameters(self):
        self.assertEqual(self.client.get('/api/v1/samples/unknown/source-page').status_code,404)
        self.assertEqual(self.client.get('/api/v1/samples/'+self.sample+'/source-page?page=2').status_code,409)
    def test_changed_pdf_after_preview_invalidates_cache(self):
        self.client.get('/api/v1/samples/'+self.sample+'/source-page')
        with (self.root/'structural.pdf').open('ab') as f:f.write(b'changed')
        self.assertEqual(self.client.get('/api/v1/samples/'+self.sample+'/source-page').status_code,409)
    def test_symlink_source_rejected(self):
        p=self.root/'structural.pdf';target=self.root/'real.pdf';p.rename(target);p.symlink_to(target)
        self.assertEqual(self.client.get('/api/v1/samples/'+self.sample+'/source-page').status_code,409)
    def test_missing_archive_is_empty_and_does_not_create_key(self):
        self.assertEqual(self.client.get('/api/v1/workspace/jobs').json()['jobs'],[])
        self.assertFalse((self.root/'history').exists())
    def test_paths_and_cloud_controls_not_exposed(self):
        r=self.client.get('/api/v1/samples/'+self.sample)
        self.assertNotIn('source_path',r.text);self.assertNotIn('source_pdf',r.text)
        self.assertEqual(self.client.post('/api/v1/extractions',json={'sample_id':self.sample,'allow_cloud':True}).status_code,422)
    def test_readonly_archive_validates_hmac(self):
        import time
        job=self.client.post('/api/v1/extractions',json={'sample_id':self.sample}).json()['job_id']
        for _ in range(200):
            state=self.client.get('/api/v1/extractions/'+job).json()
            if state['status'] in ('COMPLETED','PARTIAL'):break
            time.sleep(.03)
        archive=Archive(self.root/'jobs',self.app.state.registry)
        with patch('subprocess.Popen',side_effect=AssertionError('Replay started a worker')):
            a=archive.results(job);b=archive.results(job);self.assertEqual(a,b);self.assertTrue(a['historical'])
        p=self.root/'jobs'/job/'attempt-0001/results.json';value=load_json(p);value['body']['cloud_requests']=99;save_json(p,value)
        with self.assertRaises(DemoError):archive.results(job)
