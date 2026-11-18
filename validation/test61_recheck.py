"""T6.6 checks: correcting a misread value re-runs the checks that read it (`app/recheck.py`). No Gemini calls: a small test agent reads the sheets.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test61_recheck.py

1. Correcting a sheet number re-runs the agents that read sheets, on the version under review: the finding that quoted the number now quotes the corrected one; the answer says which agents ran and
   how many findings each has; a person's decision on the finding is kept. Withdrawing the correction restores it.
2. A correction on an older version re-runs nothing; one on a closed (approved) application is refused (409); an agent that fails does not undo the correction and is named in the answer.
3. The log has correction.rechecked.
"""
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import jobs, recheck  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from pipeline import agents  # noqa: E402
from pipeline.agents import Agent, Finding  # noqa: E402

check = t.check
EV = [{"document_id": "d", "page_id": "p", "box": [1, 2, 3, 4], "quote": "q", "source": "pdf", "role": "claim"}]


class Reader(Agent):
    id, version, discipline = "fake_reader", "1", "structural"

    def run(self, ctx, config):
        return [Finding(kind="fake.sheet", severity="issue", sentence=f"Sheet {s['number']} has no revision.", evidence=EV, keys=["S", s["title"] or ""]) for s in ctx.sheets()]


class Broken(Agent):
    id, version, discipline = "fake_broken", "1", "structural"

    def run(self, ctx, config):
        raise RuntimeError("this agent always fails")


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    agents.REGISTRY.update({"fake_reader": Reader, "fake_broken": Broken})
    saved = dict(recheck.AFFECTED)
    recheck.AFFECTED["sheets"] = ["fake_reader", "fake_broken"]
    try:
        admin, alice = w.admin, w.alice
        rev_u = authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        rev = rev_u.client(w.slug)
        pid = admin.post("/projects", json={"name": "Recheck house", "jurisdiction": "x"}).json()["id"]
        v1 = t.scalar("select id from versions where project_id = :p", p=pid)
        fid, did, pg, sh = (str(uuid.uuid4()) for _ in range(4))
        with t.owner.begin() as c:
            c.execute(text("insert into files (id, jurisdiction_id, project_id, version_id, slot, name, sha256, size, pages, status, checks, info, uploaded_at) "
                           "values (:i, :j, :p, :v, 'drawings', 'plans.pdf', :h, 10, 1, 'ok', '[]', '{}', now())"), {"i": fid, "j": w.id, "p": pid, "v": v1, "h": "a" * 64})
            c.execute(text("insert into documents (id, jurisdiction_id, project_id, version_id, file_id, kind, first_page, last_page, title, info, flags) values (:d, :j, :p, :v, :f, 'drawing_set', 1, 1, 'Plans', '{}', '[]')"),
                      {"d": did, "j": w.id, "p": pid, "v": v1, "f": fid})
            c.execute(text("insert into pages (id, jurisdiction_id, project_id, version_id, file_id, document_id, number, width, height, rotation, pdf_words, ocr, ocr_words, image_cover, notes, unread, text) "
                           "values (:i, :j, :p, :v, :f, :d, 1, 1728, 1152, 0, 0, 'none', 0, 0, '[]', '[]', '')"), {"i": pg, "j": w.id, "p": pid, "v": v1, "f": fid, "d": did})
            c.execute(text("insert into sheets (id, jurisdiction_id, project_id, version_id, page_id, document_id, number, title, sources, confidence, flags) "
                           "values (:s, :j, :p, :v, :pg, :d, 'S-1', 'Foundation plan', '{}', 'high', '[]')"), {"s": sh, "j": w.id, "p": pid, "v": v1, "pg": pg, "d": did})
        with use_jurisdiction(w.id), Session() as s:
            jobs.run_agent(s, pid, v1, "fake_reader")
        sentence = lambda: next(f for f in admin.get(f"/projects/{pid}/findings").json() if f["agent"] == "fake_reader")
        first = sentence()
        check(first["sentence"] == "Sheet S-1 has no revision.", "set-up: the finding quotes S-1")
        assert rev.post(f"/findings/{first['id']}/decision", json={"decision": "dismissed", "reason": "revision is in the title block"}).status_code == 200

        print("correcting")
        body = {"target": "sheets", "row_id": sh, "field": "number", "new_value": "S-01", "reason": "the title block says S-01"}
        r = rev.post(f"/projects/{pid}/corrections", json=body)
        check(r.status_code == 201 and r.json()["rechecked"]["fake_reader"] == 1, f"corrected: the agent ran again and has one finding ({r.json().get('rechecked')})")
        check(isinstance(r.json()["rechecked"]["fake_broken"], str) and "always fails" in r.json()["rechecked"]["fake_broken"], "the agent that failed is named, with why")
        after = sentence()
        check(after["sentence"] == "Sheet S-01 has no revision.", "the finding now quotes the corrected number")
        check(after["status"] == "dismissed" and after["decision"]["reason"] == "revision is in the title block", "and the person's decision on it is kept")
        check(t.scalar("select count(*) from corrections where project_id = :p", p=pid) == 1, "the correction itself was saved")
        cid = r.json()["id"]
        sheet = admin.get(f"/projects/{pid}/sheets").json()[0]
        check(sheet["number"] == "S-01" and sheet["corrected"]["number"]["old"] == "S-1" and sheet["corrected"]["number"]["new"] == "S-01" and sheet["corrected"]["number"]["reason"],
              "the sheets list shows the corrected number and what changed")
        r = rev.post(f"/corrections/{cid}/withdraw")
        check(r.status_code == 200 and r.json()["rechecked"]["fake_reader"] == 1 and sentence()["sentence"] == "Sheet S-1 has no revision.", "withdrawn: the checks run again and the finding quotes S-1 again")
        sheet = admin.get(f"/projects/{pid}/sheets").json()[0]
        check(sheet["number"] == "S-1" and sheet["corrected"] == {}, "and after the withdrawal the original again")
        check(t.scalar("select count(*) from activity where project_id = :p and event = 'correction.rechecked'", p=pid) == 2, "the log has correction.rechecked for each")

        print("older version and closed record")
        v2 = str(uuid.uuid4())
        with t.owner.begin() as c:
            c.execute(text("update versions set status = 'frozen', frozen_at = now() where id = :v"), {"v": v1})
            c.execute(text("insert into versions (id, jurisdiction_id, project_id, number, status, created_at) values (:v, :j, :p, 2, 'open', now())"), {"v": v2, "j": w.id, "p": pid})
        r = rev.post(f"/projects/{pid}/corrections", json={**body, "new_value": "S-001", "version": 1})
        check(r.status_code == 201 and r.json()["rechecked"] == {}, "a correction on an older version re-runs nothing")
        with t.owner.begin() as c:
            c.execute(text("update projects set state = 'approved' where id = :p"), {"p": pid})
        check(rev.post(f"/projects/{pid}/corrections", json={**body, "new_value": "S-0001"}).status_code == 409, "an approved application refuses corrections: 409")
        check(rev.post(f"/corrections/{cid}/withdraw").status_code == 409, "and refuses withdrawing one (it is withdrawn already; closed first)")
    finally:
        recheck.AFFECTED.clear()
        recheck.AFFECTED.update(saved)
        for a in ("fake_reader", "fake_broken"):
            agents.REGISTRY.pop(a, None)
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
