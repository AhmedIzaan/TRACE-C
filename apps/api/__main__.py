"""Server-owned local configuration; no browser-controlled filesystem inputs."""
import argparse
from pathlib import Path


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sample-root',type=Path,default=Path('outputs/demo_samples'))
    parser.add_argument('--job-root',type=Path,default=Path('outputs/demo_jobs'))
    args=parser.parse_args(argv)
    from .main import create_app
    import uvicorn
    uvicorn.run(create_app(sample_root=args.sample_root,job_root=args.job_root),
        host='127.0.0.1',port=8000,workers=1,access_log=False)


if __name__=='__main__':main()
