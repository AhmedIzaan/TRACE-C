"""Upload one standard package through the API and print the intake report.

Usage: python scripts/upload_package.py <packages root> <project> [api url]
"""
import sys
import time
from pathlib import Path

import requests
import yaml

FORM_KEYS = {"name", "jurisdiction", "address", "parcel", "permit_type", "permit_numbers", "cycle"}


def main():
    root, name = Path(sys.argv[1]), sys.argv[2]
    api = sys.argv[3] if len(sys.argv) > 3 else "http://localhost:8000"
    package = yaml.safe_load((root / name / "package.yaml").read_text(encoding="utf-8"))
    form = {k: v for k, v in package["project"].items() if k in FORM_KEYS and v is not None}
    form["permit_numbers"] = [str(p) for p in form.get("permit_numbers", [])]
    form["submission_type"] = package["project"].get("submission", "initial")
    project = requests.post(f"{api}/projects", json=form, timeout=30).json()
    print("project", project["id"], project["name"])
    for f in package["files"]:
        with open(root / name / f["file"], "rb") as handle:
            reply = requests.post(f"{api}/projects/{project['id']}/files", timeout=600,
                                  data={"slot": f["slot"], "note": f.get("note") or ""},
                                  files={"file": (f["file"], handle, "application/pdf")})
        reply.raise_for_status()
        print("uploaded", f["file"], reply.json()["status"])
    while True:
        report = requests.get(f"{api}/projects/{project['id']}/intake", timeout=30).json()
        if report["status"] != "checking":
            break
        time.sleep(3)
    print("intake:", report["status"], "can extract:", report["can_extract"])
    for f in report["files"]:
        print(f"  {f['name']} [{f['status']}] {f['pages']} pages")
        for c in f["checks"]:
            print(f"     {c['level']}: {c['message'][:160]}")
    for c in report["project_checks"]:
        print(f"  project {c['level']}: {c['message']}")
    return project["id"]


if __name__ == "__main__":
    main()
