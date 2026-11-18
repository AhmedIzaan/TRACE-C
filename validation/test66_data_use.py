"""T10.7 checks: the county's switch for reuse of its decisions (`data_use` in the settings; `app/improvement.py`; B6). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test66_data_use.py

1. Off by default: the preview says so, counts the decisions and shows no example; `examples()` is empty even though decisions exist.
2. Turning it on needs who agreed and a real, not-future date (422 with the path); once valid it is a new settings version that names `data_use` as changed, and is logged.
3. On: the examples are the latest confirmed/edited/dismissed decisions (a reopened finding is not one), with the application's name, address, people, licence, record number, emails and
   phone numbers removed from the sentence, reason and edited sentence; no project id and no person's id is in an example.
4. Off again: no examples; every change is in the settings history. Only a county admin reads the preview.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import improvement, jobs  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from pipeline import agents  # noqa: E402
from pipeline.agents import Agent, Finding  # noqa: E402

check = t.check
EV = [{"document_id": "d", "page_id": "p", "box": [0, 0, 1, 1], "quote": "q", "source": "pdf", "role": "claim"}]


class Fake(Agent):
    id, version, discipline = "fake_data_use", "1", "structural"
    sentences = {"A": "The Cedar Court Residence footing on S-2 is 18 in; Pat Engineer (PE-12345, pat@firm.example, 555-010-0199) says 24 in at 4 Cedar Court.",
                 "B": "Sheet S-9 is not in the set.", "C": "The slab on S-3 has no thickness."}

    def run(self, ctx, config):
        return [Finding(kind="fake.x", severity="issue", sentence=s, evidence=EV, keys=[k]) for k, s in self.sentences.items()]


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    agents.REGISTRY["fake_data_use"] = Fake
    try:
        admin, alice = w.admin, w.alice
        rev_u, lead_u = authkit.new_user(t.owner, "rev"), authkit.new_user(t.owner, "lead")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        authkit.add_membership(t.owner, lead_u, w.id, "review_lead")
        rev, lead = rev_u.client(w.slug), lead_u.client(w.slug)
        pid = admin.post("/projects", json={"name": "Cedar Court Residence", "jurisdiction": "x", "address": "4 Cedar Court", "engineer_name": "Pat Engineer", "engineer_license": "PE-12345"}).json()["id"]
        version = t.scalar("select id from versions where project_id = :p", p=pid)
        with use_jurisdiction(w.id), Session() as s:
            jobs.run_agent(s, pid, version, "fake_data_use")
        fl = {f["sentence"][:9]: f for f in admin.get(f"/projects/{pid}/findings").json() if f["agent"] == "fake_data_use"}
        decide = lambda key, **body: rev.post(f"/findings/{fl[key]['id']}/decision", json=body)
        check(decide("The Cedar", decision="dismissed", reason="Pat Engineer answered by phone, 555-010-0199").status_code == 200, "set-up: one dismissed, with a name and a number in the reason")
        check(decide("Sheet S-9", decision="confirmed").status_code == 200, "set-up: one confirmed")
        check(decide("The slab ", decision="confirmed").status_code == 200 and decide("The slab ", decision="reopened").status_code == 200, "set-up: one confirmed then reopened")

        print("off by default")
        p = admin.get("/data-use/preview").json()
        check(p["enabled"] is False and p["decisions"] == 2 and p["by_decision"] == {"dismissed": 1, "confirmed": 1} and p["examples"] == [], f"off: counts shown, no example ({p})")
        with use_jurisdiction(w.id), Session() as s:
            check(improvement.examples(s) == [], "examples() is empty while it is off")

        print("turning it on")
        put = lambda data_use, **extra: admin.put("/settings", json={"content": {"data_use": data_use}, **extra})
        r = put({"improve_checks": True})
        paths = {e["path"] for e in r.json()["detail"]["errors"]} if r.status_code == 422 else set()
        check(r.status_code == 422 and {"data_use/agreed_by", "data_use/agreed_on"} <= paths, f"on without who and when: 422 ({paths})")
        check(put({"improve_checks": True, "agreed_by": "Pat Clerk", "agreed_on": "2999-01-01"}).status_code == 422, "a date in the future: 422")
        check(put({"improve_checks": True, "agreed_by": "Pat Clerk", "agreed_on": "2026-02-30"}).status_code == 422, "not a real date: 422")
        check(put({"improve_checks": True, "agreed_by": "Pat Clerk", "agreed_on": "2026-11-01", "extra": 1}).status_code == 422, "an unknown field: 422")
        check(admin.get("/data-use/preview").json()["enabled"] is False, "none of those switched it on")
        r = put({"improve_checks": True, "agreed_by": "Pat Clerk, Records Manager", "agreed_on": "2026-11-01"})
        check(r.status_code == 200, f"on with who and when: saved ({r.status_code})")
        hist = admin.get("/settings/history").json()
        check(hist[0]["changed"] == ["data_use"] and hist[0]["created_by"], "a new settings version names data_use as changed, with who saved it")
        check(t.scalar("select count(*) from activity where jurisdiction_id = :j and event = 'settings.saved'", j=w.id) >= 1, "and it is in the activity log")

        print("what is copied")
        p = admin.get("/data-use/preview").json()
        check(p["enabled"] is True and len(p["examples"]) == 2, f"on: two examples (the reopened one is not a decision) ({len(p['examples'])})")
        by = {e["decision"]: e for e in p["examples"]}
        a = by["dismissed"]
        blob = " ".join(str(v) for v in a.values())
        for secret in ("Cedar", "Pat Engineer", "Engineer", "PE-12345", "pat@firm.example", "555-010-0199", "4 Cedar"):
            check(secret.lower() not in blob.lower(), f"removed from the example: {secret!r}")
        check("footing on S-2 is 18 in" in a["sentence"] and a["kind"] == "fake.x" and a["agent"] == "fake_data_use" and a["discipline"] == "structural", "the technical content stays")
        check(by["confirmed"]["sentence"] == "Sheet S-9 is not in the set.", "a sentence with nothing identifying is unchanged")
        check(not ({"project_id", "decided_by", "version_id", "id"} & set(a)), "no project, version, decision or person id in an example")
        check(improvement.scrub("see a@b.co and +1 (555) 010-0199", []) == "see [removed] and [removed]" and improvement.scrub("x", ["ab"]) == "x", "scrub: emails and numbers; no empty or tiny terms")

        print("turning it off")
        check(put({"improve_checks": False}).status_code == 200 and admin.get("/data-use/preview").json()["examples"] == [], "off again: no examples")
        check(len(admin.get("/settings/history").json()) == 2, "two versions: on, off")

        print("who")
        check(rev.get("/data-use/preview").status_code == 403 and lead.get("/data-use/preview").status_code == 403, "a reviewer and a review lead cannot see the preview")
        check(alice.get("/data-use/preview").status_code in (403, 404), "nor the applicant")
    finally:
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
