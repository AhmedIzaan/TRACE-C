"""T6.7 checks: a county's standard comments (`app/comment_templates.py`). No Gemini calls: a small test agent makes the findings.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test60_templates.py

1. The library: a lead or admin writes it (title, wording, optional code and section); reviewers read it; a section needs its code and the code must be one we know; search, filter by code
   and section; archiving hides a template (archived ones can be listed) and a change is logged.
2. A comment can start from a template: the wording and the code reference (with the application's edition) come from it; a body written by hand wins; an archived or unknown template is 404.
3. "Make comment" from a finding that cites a code section the library has a template for uses the county's wording; a person's edited wording wins over it; a finding with no template keeps
   the checker's sentence. Editing a template afterwards changes no comment already made.
4. Not for the applicant or an outsider.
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
from app import jobs  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from pipeline import agents  # noqa: E402
from pipeline.agents import Agent, Finding  # noqa: E402

check = t.check
EV = [{"document_id": "d", "page_id": "p", "box": [1, 2, 3, 4], "quote": "q", "source": "pdf", "role": "claim"}]


class Fake(Agent):
    id, version, discipline = "fake_templates", "1", "structural"

    def run(self, ctx, config):
        return [Finding(kind="fake.a", severity="issue", sentence="Footing is 18 in.", evidence=EV, keys=["A"], code_ref={"code": "IBC", "edition": "2021", "section": "1809.4"}),
                Finding(kind="fake.b", severity="issue", sentence="Seal date missing.", evidence=EV, keys=["B"], code_ref={"code": "IBC", "edition": "2021", "section": "107.3.4"}),
                Finding(kind="fake.c", severity="possible", sentence="Sheet S-9 is not in the set.", evidence=EV, keys=["C"])]


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    agents.REGISTRY["fake_templates"] = Fake
    try:
        admin, alice, bob = w.admin, w.alice, w.bob
        lead_u, rev_u = authkit.new_user(t.owner, "lead"), authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, lead_u, w.id, "review_lead")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        lead, rev = lead_u.client(w.slug), rev_u.client(w.slug)
        assert admin.put("/settings", json={"content": {"codes": [{"code": "IBC", "edition": "2021", "effective_from": "2022-01-01"}]}, "base_version": 0}).status_code == 200

        print("the library")
        body = {"title": "Footing bearing", "body": "Revise the footing width so the soil bearing pressure in the geotechnical report is not exceeded.", "code": "ibc", "section": "1809.4"}
        check(rev.post("/comment-templates", json=body).status_code == 403, "a reviewer cannot write the library")
        r = lead.post("/comment-templates", json=body)
        tpl = r.json()
        check(r.status_code == 201 and tpl["code"] == "IBC" and tpl["section"] == "1809.4" and not tpl["archived"], "a lead writes one (the code is upper-cased)")
        check(lead.post("/comment-templates", json={"title": "x", "body": "y", "section": "1809.4"}).status_code == 422, "a section without its code: 422")
        check(lead.post("/comment-templates", json={"title": "x", "body": "y", "code": "XYZ"}).status_code == 422, "an unknown code: 422")
        check(lead.post("/comment-templates", json={"title": " ", "body": "y"}).status_code == 422 or lead.post("/comment-templates", json={"title": "", "body": "y"}).status_code == 422, "no title: 422")
        general = admin.post("/comment-templates", json={"title": "Scale missing", "body": "Show the drawing scale on every sheet."}).json()
        check([x["title"] for x in rev.get("/comment-templates").json()] == ["Footing bearing", "Scale missing"], "reviewers read the library, by title")
        check([x["title"] for x in rev.get("/comment-templates", params={"q": "scale"}).json()] == ["Scale missing"], "search the title and wording")
        check([x["title"] for x in rev.get("/comment-templates", params={"code": "ibc", "section": "1809.4"}).json()] == ["Footing bearing"], "filter by code and section")
        r = lead.patch(f"/comment-templates/{general['id']}", json={"body": "Show the scale on each sheet of the set."})
        check(r.status_code == 200 and r.json()["body"].startswith("Show the scale on each"), "a lead changes the wording")
        check(rev.patch(f"/comment-templates/{general['id']}", json={"body": "x"}).status_code == 403, "a reviewer cannot")

        print("a comment from a template")
        pid = admin.post("/projects", json={"name": "Template house", "jurisdiction": "x"}).json()["id"]
        c = rev.post(f"/projects/{pid}/comments", json={"template_id": tpl["id"]}).json()
        check(c["body"] == tpl["body"] and c["code_ref"] == {"code": "IBC", "edition": "2021", "section": "1809.4"}, "the wording and the code reference (with the application's edition) come from the template")
        c2 = rev.post(f"/projects/{pid}/comments", json={"template_id": general["id"], "body": "Our own words."}).json()
        check(c2["body"] == "Our own words." and c2["code_ref"] is None, "a body written by hand wins; a template with no section carries no code reference")
        check(t.scalar("select count(*) from activity where project_id = :p and event = 'comment.created' and payload->>'template_id' = :t", p=pid, t=tpl["id"]) == 1, "the creation says which template")
        check(rev.post(f"/projects/{pid}/comments", json={"template_id": "nope"}).status_code == 404, "an unknown template: 404")

        print("make comment from a finding")
        v = t.scalar("select id from versions where project_id = :p", p=pid)
        with use_jurisdiction(w.id), Session() as s:
            jobs.run_agent(s, pid, v, "fake_templates")
        f = {x["kind"]: x for x in admin.get(f"/projects/{pid}/findings").json() if x["agent"] == "fake_templates"}
        fresh = lead.post("/comment-templates", json={"title": "Seal date", "body": "Provide the date of the engineer's seal on S-4 as the code requires.", "code": "IBC", "section": "107.3.4"}).json()
        r = rev.post(f"/projects/{pid}/comments", json={"finding_id": f["fake.b"]["id"]}).json()
        check(r["body"] == fresh["body"] and r["finding_fingerprint"] == f["fake.b"]["fingerprint"], "a finding that cites a section the library covers: the county's wording")
        r = rev.post(f"/projects/{pid}/comments", json={"finding_id": f["fake.c"]["id"]}).json()
        check(r["body"] == "Sheet S-9 is not in the set.", "a finding with no code section keeps the checker's sentence")
        assert rev.post(f"/findings/{f['fake.a']['id']}/decision", json={"decision": "edited", "edited_sentence": "The footing on S-2 is too narrow for the soils report."}).status_code == 200
        r = rev.post(f"/projects/{pid}/comments", json={"finding_id": f["fake.a"]["id"]}).json()
        check(r["body"] == "The footing on S-2 is too narrow for the soils report.", "a person's edited wording wins over the template")

        print("archiving and changing")
        lead.patch(f"/comment-templates/{tpl['id']}", json={"body": "A completely new wording."})
        check(rev.get(f"/projects/{pid}/comments").json()[0]["body"].startswith("Revise the footing width"), "changing a template changes no comment already made")
        check(lead.delete(f"/comment-templates/{fresh['id']}").status_code == 204 and "Seal date" not in [x["title"] for x in rev.get("/comment-templates").json()], "archived: gone from the library")
        check("Seal date" in [x["title"] for x in rev.get("/comment-templates", params={"archived": True}).json()], "but listed when asked for")
        check(rev.post(f"/projects/{pid}/comments", json={"template_id": fresh["id"]}).status_code == 404, "an archived template cannot be used: 404")
        check(lead.delete(f"/comment-templates/{fresh['id']}").status_code == 404, "archiving twice: 404")
        events = {r[0] for r in t.owner.connect().execute(text("select event from activity where jurisdiction_id = :j and event like 'template.%'"), {"j": w.id})}
        check(events == {"template.created", "template.updated", "template.archived"}, "the log has created, updated and archived")

        print("who")
        check(alice.get("/comment-templates").status_code in (403, 404) and bob.get("/comment-templates").status_code in (403, 404), "the applicant and an outsider cannot read the library")
    finally:
        agents.REGISTRY.pop("fake_templates", None)
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
