"""Test-only executable: existing worker/orchestration with offline OCR fixtures."""
from src.demo_pipeline import worker
from tests.demo_pipeline.test_pipeline import Runner
original=worker.execute_side

def execute(*args,**kwargs):
    import os,time
    runner=Runner()
    def stage(name,*args):
        if name=='DOCTR_VERIFICATION' and os.environ.get('TRACE_C_TEST_SECONDARY_FAIL_ONCE'):
            from pathlib import Path
            import sys
            target=Path(sys.argv[sys.argv.index('--cache')+1])
            target.mkdir(parents=True,exist_ok=True);marker=target/'test-secondary-once'
            if not marker.exists():marker.write_text('attempted');raise RuntimeError('FAKE_SECONDARY_FAILURE')
        if name=='DOCTR_VERIFICATION':time.sleep(min(2,float(os.environ.get('TRACE_C_TEST_SECONDARY_SLEEP','0'))))
        return runner(name,*args)
    return original(*args,stage_runner=stage,**kwargs)
worker.execute_side=execute
if __name__=='__main__':raise SystemExit(worker.main())
