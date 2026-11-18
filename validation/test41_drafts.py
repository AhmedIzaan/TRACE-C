"""T3.3 checks: the applicant's drafts (`backend/app/applications.py`) and that county staff never see them. No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test41_drafts.py

Creates two throwaway counties (A with a published house type, B with a published house type too) and removes everything at the end.
1. Start: a user with no role starts a draft; pinned to the published version; state draft; version 1 exists; activity row; unknown or
   inactive types 404/409; a platform root cannot apply; no session 401.
2. Autosave: partial answers merge, a null removes a field, invalid answers are saved and come back as errors, the step is kept, name/address
   are copied to the columns, too long 413.
3. Owner only: another user, or the right id under the wrong county, is 404 on read, save and delete.
4. Hidden from staff: not in the county's list, 404 on read, extract refused; the applicant now has the applicant role there.
5. List: the caller's applications across counties, newest change first.
6. Delete: drafts only; a non-draft is 409; activity row; the draft is gone.
7. Rate limit: over DRAFTS_PER_DAY a day is 429.
"""
import sys
import time
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

import authkit  # noqa: E402
from app import applications, auth, config  # noqa: E402
from app.main import app  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


def reset_rate():
    r = auth.redis()
    for pattern in ("draft_rate:*", "login_fail:*"):
        for key in r.scan_iter(pattern):
            r.delete(key)


class World:
    pass


def make_world(suffix):
    w = World()
    w.slug = {k: f"p41-{k}-{suffix}" for k in "ab"}
    w.id = {k: str(uuid.uuid4()) for k in "ab"}
    with owner.begin() as c:
        for k in "ab":
            c.execute(text("insert into jurisdictions (id, name, slug, state, settings, adopted_codes) values (:i, :n, :s, 'TX', '{}', '{}')"),
                      {"i": w.id[k], "n": f"Drafts {k.upper()} County", "s": w.slug[k]})
    return w


def build(w):
    mk = authkit.new_user
    w.u = {n: mk(owner, n) for n in ("admin_a", "admin_b", "alice", "bob")}
    w.u["root"] = mk(owner, "root", root=True)
    authkit.add_membership(owner, w.u["admin_a"], w.id["a"], "county_admin")
    authkit.add_membership(owner, w.u["admin_b"], w.id["b"], "county_admin")
    w.admin = w.u["admin_a"].client(w.slug["a"])
    w.admin_b = w.u["admin_b"].client(w.slug["b"])
    for client in (w.admin, w.admin_b):
        assert client.post("/permit-types", json={"template": "house"}).status_code == 201
        assert client.post("/permit-types/house/publish").status_code == 200
    assert w.admin.post("/permit-types", json={"template": "house", "key": "off", "name": "Off"}).status_code == 201
    assert w.admin.post("/permit-types/off/publish").status_code == 200
    assert w.admin.patch("/permit-types/off", json={"active": False}).status_code == 200
    w.alice = w.u["alice"].client(w.slug["a"])
    w.bob = w.u["bob"].client(w.slug["a"])


def start(w):
    print("start")
    a = w.slug["a"]
    r = w.alice.post(f"/portal/{a}/applications", json={"permit_type": "house"})
    body = r.json()
    check(r.status_code == 201 and body["state"] == "draft" and body["permit_type"]["key"] == "house" and body["config_version"] == 1,
          "a user with no role starts a draft, pinned to the published version")
    w.draft = body["id"]
    check(body["form"]["schema"]["properties"] and body["answers"] == {} and isinstance(body["slots"], list), "the draft carries its form, answers and slots")
    check(scalar("select count(*) from versions where project_id = :p", p=w.draft) == 1, "version 1 exists for its files")
    check(scalar("select owner_user_id from projects where id = :p", p=w.draft) == w.u["alice"].id, "owned by the applicant")
    check(scalar("select count(*) from activity where project_id = :p and event = 'application.draft_created'", p=w.draft) == 1, "activity: application.draft_created")
    check(w.alice.post(f"/portal/{a}/applications", json={"permit_type": "nope"}).status_code == 404, "an unknown permit type: 404")
    check(w.alice.post(f"/portal/{a}/applications", json={"permit_type": "off"}).status_code == 409, "an inactive permit type: 409")
    check(w.alice.post("/portal/no-such-county/applications", json={"permit_type": "house"}).status_code == 404, "an unknown county: 404")
    check(w.u["root"].client(a).post(f"/portal/{a}/applications", json={"permit_type": "house"}).status_code in (403,), "a platform root cannot apply: 403")
    check(TestClient(app).post(f"/portal/{a}/applications", json={"permit_type": "house"}).status_code == 401, "no session: 401")


def autosave(w):
    print("autosave")
    url = f"/portal/{w.slug['a']}/applications/{w.draft}"
    props = w.alice.get(url).json()["form"]["schema"]["properties"]
    r = w.alice.patch(url, json={"answers": {"name": "Alice house", "address": "1 Test Lane"}, "step": 1})
    body = r.json()
    check(r.status_code == 200 and body["answers"]["name"] == "Alice house" and body["draft_step"] == 1, "partial answers saved with the step")
    r = w.alice.patch(url, json={"answers": {"scope": "A new garage"}})
    check(r.json()["answers"] == {"name": "Alice house", "address": "1 Test Lane", "scope": "A new garage"} and r.json()["draft_step"] == 1,
          "a second save merges; the step is kept")
    r = w.alice.patch(url, json={"answers": {"scope": None}})
    check("scope" not in r.json()["answers"], "a null removes the field")
    bad_field = next((k for k, v in props.items() if v.get("type") == "boolean"), None)
    if bad_field:
        r = w.alice.patch(url, json={"answers": {bad_field: "not a boolean"}})
        check(r.status_code == 200 and r.json()["answers"][bad_field] == "not a boolean" and any(e["path"].startswith(bad_field) for e in r.json()["errors"]),
              "an invalid answer is saved and comes back as an error on its field")
        w.alice.patch(url, json={"answers": {bad_field: None}})
    check(scalar("select name from projects where id = :p", p=w.draft) == "Alice house" and scalar("select address from projects where id = :p", p=w.draft) == "1 Test Lane",
          "name and address are copied to the application's columns")
    check(w.alice.patch(url, json={"answers": {"x": "y" * (applications.MAX_ANSWERS + 10)}}).status_code == 413, "answers too long: 413")


def owner_only(w):
    print("owner only")
    url = f"/portal/{w.slug['a']}/applications/{w.draft}"
    check(w.bob.get(url).status_code == 404 and w.bob.patch(url, json={"answers": {"name": "x"}}).status_code == 404 and w.bob.delete(url).status_code == 404,
          "another user: 404 on read, save and delete")
    wrong = f"/portal/{w.slug['b']}/applications/{w.draft}"
    check(w.alice.get(wrong).status_code == 404 and w.alice.patch(wrong, json={"answers": {"name": "x"}}).status_code == 404,
          "the right id under another county: 404")


def hidden(w):
    print("hidden from staff")
    ids = [p["id"] for p in w.admin.get("/projects").json()]
    check(w.draft not in ids, "the draft is not in the county's project list")
    check(w.admin.get(f"/projects/{w.draft}").status_code == 404, "staff reading the draft: 404")
    check(w.admin.post(f"/projects/{w.draft}/extract").status_code in (404, 409), "extracting the draft is refused")
    check(w.alice.get("/me/access").json()["role"] == "applicant", "the applicant has the applicant role in the county now")
    check(w.alice.get(f"/projects/{w.draft}").status_code == 200, "the applicant reads its own draft through /projects too")


def listing(w):
    print("list")
    r = w.u["alice"].client(w.slug["b"]).post(f"/portal/{w.slug['b']}/applications", json={"permit_type": "house"})
    w.draft_b = r.json()["id"]
    mine = w.alice.get("/portal/applications").json()
    check([a["id"] for a in mine][:2] == [w.draft_b, w.draft] and {a["county"]["slug"] for a in mine} == set(w.slug.values()),
          "the caller's applications across counties, newest change first")
    time.sleep(0.01)
    w.alice.patch(f"/portal/{w.slug['a']}/applications/{w.draft}", json={"step": 2})
    check(w.alice.get("/portal/applications").json()[0]["id"] == w.draft, "an autosave moves it to the top")
    check(w.bob.get("/portal/applications").json() == [], "another user sees none of them")


def delete(w):
    print("delete")
    url = f"/portal/{w.slug['b']}/applications/{w.draft_b}"
    check(w.alice.delete(url).status_code == 204, "deleting a draft: 204")
    check(scalar("select count(*) from projects where id = :p", p=w.draft_b) == 0, "the draft is gone")
    check(scalar("select count(*) from activity where project_id = :p and event = 'application.draft_deleted'", p=w.draft_b) == 1, "activity: application.draft_deleted")
    with owner.begin() as c:
        c.execute(text("update projects set state = 'in_review' where id = :p"), {"p": w.draft})
    url = f"/portal/{w.slug['a']}/applications/{w.draft}"
    check(w.alice.delete(url).status_code == 409 and w.alice.patch(url, json={"step": 1}).status_code == 409, "a submitted application cannot be deleted or edited here: 409")
    check(w.draft in [p["id"] for p in w.admin.get("/projects").json()], "once out of draft, staff see it")


def rate_limit(w):
    print("rate limit")
    reset_rate()
    client, slug = w.u["bob"].client(w.slug["a"]), w.slug["a"]
    codes = [client.post(f"/portal/{slug}/applications", json={"permit_type": "house"}).status_code for _ in range(applications.DRAFTS_PER_DAY + 1)]
    check(codes[:-1] == [201] * applications.DRAFTS_PER_DAY and codes[-1] == 429, f"over {applications.DRAFTS_PER_DAY} drafts a day: 429")


def cleanup(w):
    authkit.remove_users(owner)
    with owner.begin() as c:
        c.execute(text("select set_config('app.purge_config', 'on', true)"))
        c.execute(text("select set_config('app.purge_settings', 'on', true)"))
        for j in w.id.values():
            authkit.purge_activity(c, "jurisdiction_id = :j", j=j)
            c.execute(text("delete from outbox where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from memberships where jurisdiction_id = :j"), {"j": j})
            c.execute(text("update projects set permit_type_id = null, config_version_id = null where jurisdiction_id = :j"), {"j": j})
            c.execute(text("update permit_types set current_version_id = null where jurisdiction_id = :j"), {"j": j})
            for t in ("jobs", "files", "versions", "projects", "config_versions", "permit_types", "record_counters", "jurisdiction_settings"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from jurisdictions where id = :j"), {"j": j})
        c.execute(text("select set_config('app.purge_platform_events', 'on', true)"))
        c.execute(text("delete from platform_events where target = any(:t)"), {"t": [f"jurisdiction:{j}" for j in w.id.values()]})
    reset_rate()


def main():
    w = World()
    with owner.connect() as c:
        w.id = {f"old{i}": r[0] for i, r in enumerate(c.execute(text("select id from jurisdictions where slug like 'p41-%'")))}
    cleanup(w)
    w = make_world(uuid.uuid4().hex[:6])
    try:
        build(w)
        start(w)
        autosave(w)
        owner_only(w)
        hidden(w)
        listing(w)
        delete(w)
        rate_limit(w)
    finally:
        cleanup(w)
    check(scalar("select count(*) from jurisdictions where slug like 'p41-%'") == 0, "cleanup: the test counties are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
