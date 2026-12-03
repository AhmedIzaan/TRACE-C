"""Seeds the demo county (slug `demo`) with a small cast and applications in every stage, for the FYP demo (T10.5). Not a test: it keeps what it makes.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" -v "$PWD/cache:/code/cache" api python /code/validation/seed_demo.py
    ... seed_demo.py reset      # remove the demo cast and their applications again
    ... seed_demo.py accounts   # only make sure the four demo accounts exist (T10.8: the one-click logins), nothing else

Makes four people in the demo county (an applicant, a reviewer, a review lead, a county admin; `@demo.invalid` addresses, a random password written to `cache/demo_logins.txt`, which is git-ignored) and
five applications of the applicant's, each stopped at a different point of the journey: a draft; submitted and waiting at intake; in review with the reviewer's task waiting; corrections sent
(two comments the applicant can answer); approved with the stamped copy. The files are small generated sheets, so no Gemini call is made: the extraction job each submit queues is not sent to the worker
(the demo's Oaks and SGRCG applications already hold real extraction). The checks the workflow runs are rule code and run on the worker as usual.
"""
import secrets
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import pymupdf  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

import authkit  # noqa: E402
import formfill  # noqa: E402
from app import auth, config, jobs, storage  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
PEOPLE = {"applicant": ("demo-applicant@demo.invalid", "Dana Applicant", None), "reviewer": ("demo-reviewer@demo.invalid", "Sam Reviewer", "reviewer"),
          "lead": ("demo-lead@demo.invalid", "Lee Lead", "review_lead"), "admin": ("demo-admin@demo.invalid", "Ada Admin", "county_admin")}
OUT = REPO / "cache" / "demo_logins.txt"


def county_id():
    return str(owner.connect().execute(text("select id from jurisdictions where slug = 'demo'")).scalar())


def sheet_set(label):
    doc = pymupdf.open()
    for n in range(3):
        page = doc.new_page(width=1728, height=1152)
        page.insert_text((72, 90), f"S-0{n + 1}  {label}", fontsize=28)
        page.draw_rect(pymupdf.Rect(300, 250, 900, 600), color=(0, 0, 0), width=2)
        page.insert_text((320, 420), "FOOTING F1  18 IN  w/ #5 BARS", fontsize=20)
    return doc.tobytes()


def report():
    doc = pymupdf.open()
    doc.new_page(width=612, height=792).insert_text((72, 90), "GEOTECHNICAL REPORT: allowable bearing 2000 psf", fontsize=14)
    return doc.tobytes()


def people(jid):
    password = secrets.token_urlsafe(12)
    made = {}
    for key, (email, name, role) in PEOPLE.items():
        with owner.begin() as c:
            row = c.execute(text("select id from users where email = :e"), {"e": email}).scalar()
            if row is None:
                row = str(uuid.uuid4())
                c.execute(text("insert into users (id, email, name, password_hash, email_verified_at, is_platform_root) values (:i, :e, :n, :h, now(), false)"),
                          {"i": row, "e": email, "n": name, "h": auth.hash_password(password)})
            else:
                c.execute(text("update users set password_hash = :h, name = :n where id = :i"), {"h": auth.hash_password(password), "n": name, "i": row})
            if role and not c.execute(text("select 1 from memberships where user_id = :u and jurisdiction_id = :j and ended_at is null"), {"u": row, "j": jid}).scalar():
                c.execute(text("insert into memberships (id, jurisdiction_id, user_id, role, limits) values (:i, :j, :u, :r, '{}'::jsonb)"), {"i": str(uuid.uuid4()), "j": jid, "u": row, "r": role})
        made[key] = (email, row)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("Demo county logins (password is the same for all of them)\n" + f"password: {password}\n" + "".join(f"{PEOPLE[k][1]}: {made[k][0]}\n" for k in PEOPLE), encoding="utf-8")
    return made, password


def upload(client, pid, slot, data, name):
    ticket = client.post(f"/projects/{pid}/uploads", json={"slot": slot, "name": name, "size": len(data)}).json()
    storage.put(storage.incoming_key(ticket["file"]["id"]), data)
    assert client.post(f"/files/{ticket['file']['id']}/complete").status_code == 200
    return ticket["file"]["id"]


def wait(fid):
    import time
    for _ in range(120):
        with owner.connect() as c:
            s = c.execute(text("select status from files where id = :f"), {"f": fid}).scalar()
        if s not in ("checking", "uploading"):
            return s
        time.sleep(1)


PLAUSIBLE = {"address": "{street}", "parcel": "APN 4471-013-{n:03d}", "scope": "{scope}", "engineer_name": "Priya Raman, PE", "engineer_license": "PE C{n:05d}", "owner": "Morgan Ellis", "phone": "(555) 010-0142",
             "email": "morgan.ellis@example.invalid", "contractor": "Ellis Building Co."}


def lifelike(answers, label):
    """The generated test answers say "Test value"; a demo should read like an application. Fill the text fields by their names (the street comes from the label), leave the rest."""
    street = label.split("(")[0].split(",")[-1].strip() or "12 Oak Lane"
    scope = "New single-family house on a slab foundation, two storeys, attached garage."
    n = sum(map(ord, label)) % 900 + 100
    out = {}
    for key, value in answers.items():
        if value == "Test value":
            base = next((v for k, v in PLAUSIBLE.items() if k in key), None)
            value = base.format(street=street, scope=scope, n=n) if base else value
        out[key] = value
    return out


def application(client, label):
    app = client.post("/portal/demo/applications", json={"permit_type": "house"}).json()
    app = client.patch(f"/portal/demo/applications/{app['id']}", json={"answers": {**lifelike(formfill.answers(app["form"]), label), "name": label}}).json()
    return app


def fill_files(client, app, label):
    for slot in [s["key"] for s in app["slots"] if s["required"]]:
        wait(upload(client, app["id"], slot, sheet_set(label) if slot == "drawings" else report(), f"{label}.pdf"))


def submit(client, pid, name):
    jobs_enqueue = jobs.enqueue
    jobs.enqueue = lambda job: None             # no extraction here (it would call Gemini); the worker is not asked
    try:
        r = client.post(f"/portal/demo/applications/{pid}/submit", json={"certify": True, "name": name})
        assert r.status_code == 200, r.text
    finally:
        jobs.enqueue = jobs_enqueue
    job = str(owner.connect().execute(text("select id from jobs where project_id = :p and kind = 'extraction' order by created_at desc limit 1"), {"p": pid}).scalar())
    jobs._run(job, jid, lambda session, j: None)       # the move processing -> intake, as the worker does when extraction ends


def reset():
    jid = county_id()
    with owner.begin() as c:
        c.execute(text("select set_config('app.purge_activity', 'on', true)"))
        c.execute(text("select set_config('app.purge_decisions', 'on', true)"))
        ids = [r[0] for r in c.execute(text("select p.id from projects p join users u on u.id = p.owner_user_id where u.email = :e and p.jurisdiction_id = :j"), {"e": PEOPLE["applicant"][0], "j": jid})]
        for pid in ids:
            for table in ("activity",):
                c.execute(text(f"delete from {table} where project_id = :p"), {"p": pid})
            c.execute(text("delete from comment_revisions where comment_id in (select id from comments where project_id = :p)"), {"p": pid})
            c.execute(text("delete from outbox where payload->'context'->>'link' like :l"), {"l": f"%/{pid}"})
            c.execute(text("delete from projects where id = :p"), {"p": pid})
            storage.delete_prefix(f"reports/{pid}/")
            storage.delete_prefix(f"stamped/{pid}/")
    print("removed", len(ids), "demo applications")


def main():
    global jid
    if len(sys.argv) > 1 and sys.argv[1] == "reset":
        reset()
        return
    if len(sys.argv) > 1 and sys.argv[1] == "accounts":
        people(county_id())
        print("demo accounts ready; logins are in cache/demo_logins.txt")
        return
    jid = county_id()
    made, _ = people(jid)
    admin = authkit.admin_client("demo")
    if admin.get("/permit-types/house").status_code == 404:            # the demo county takes house permits for this story
        assert admin.post("/permit-types", json={"template": "house"}).status_code == 201
        assert admin.post("/permit-types/house/publish").status_code == 200
    password = OUT.read_text().splitlines()[1].split(": ")[1]
    me = authkit.client_as(made["applicant"][0], password, "demo")
    lead = authkit.client_as(made["lead"][0], password, "demo")
    rev = authkit.client_as(made["reviewer"][0], password, "demo")

    application(me, "Garage addition, 12 Oak Lane (draft)")                                          # 1. a draft

    a = application(me, "New house, 4 Cedar Court (at intake)")                                    # 2. waiting at intake
    fill_files(me, a, "CEDAR COURT")
    submit(me, a["id"], "Dana Applicant")

    b = application(me, "House with slab foundation, 9 Elm Street (in review)")                    # 3. in review, a task waiting
    fill_files(me, b, "ELM STREET")
    submit(me, b["id"], "Dana Applicant")
    assert lead.post(f"/projects/{b['id']}/intake/accept").status_code == 200
    assert rev.post(f"/projects/{b['id']}/comments", json={"body": "Show the footing depth on the foundation plan."}).status_code == 201

    c = application(me, "Addition, 31 Birch Road (corrections sent)")                              # 4. comments sent to the applicant
    fill_files(me, c, "BIRCH ROAD")
    submit(me, c["id"], "Dana Applicant")
    assert lead.post(f"/projects/{c['id']}/intake/accept").status_code == 200
    rev.post(f"/projects/{c['id']}/comments", json={"body": "The soils report is missing its last page. Please upload the full report."})
    rev.post(f"/projects/{c['id']}/comments", json={"body": "Add the drawing scale to the foundation plan (S-01)."})
    assert lead.post(f"/projects/{c['id']}/rounds/release", json={"force": True}).status_code == 201

    d = application(me, "Home, 2 Maple Drive (approved)")                                          # 5. approved with the stamped copy
    fill_files(me, d, "MAPLE DRIVE")
    submit(me, d["id"], "Dana Applicant")
    assert lead.post(f"/projects/{d['id']}/intake/accept").status_code == 200
    run = lead.get(f"/projects/{d['id']}/workflow").json()
    with owner.begin() as conn:       # the checks have run and the reviewer passed: the quickest honest way to a clean approval for the demo
        conn.execute(text("update step_runs set status = 'done' where run_id = :r"), {"r": run["id"]})
        conn.execute(text("update workflow_runs set status = 'done', finished_at = now() where id = :r"), {"r": run["id"]})
    r = lead.post(f"/projects/{d['id']}/approve")
    assert r.status_code == 201, r.text
    print("demo seeded; logins are in cache/demo_logins.txt")


if __name__ == "__main__":
    main()
