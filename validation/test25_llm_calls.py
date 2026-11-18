"""T0.12 checks: the Gemini call log (`llm_calls`) and the shared rate limiter. No Gemini calls: the engine part
uses a fake client and a fake Redis; the stack part reads rows written by an OFFLINE extraction (cache only).

    python validation/test25_llm_calls.py                       # engine part (no stack, no key)
    python validation/test25_llm_calls.py stack <project_id> <version_number> [delete]
        # inside the api container, after the version was extracted by an offline worker (GEMINI_OFFLINE=1):
        # checks the llm_calls rows against the job summary; `delete` then removes that version (never v1)
        # and checks nothing of it is left and v1 is untouched.
Run the stack part from the main folder with the worktree mounted over the code:
    docker compose run --rm --no-deps -v <wt>/backend:/code/backend -v <wt>/pipeline:/code/pipeline \
        -v <wt>/validation:/code/validation api python validation/test25_llm_calls.py stack <id> <n> [delete]
"""
import sys
import tempfile
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from pipeline import gemini  # noqa: E402
from pipeline.ratelimit import RateLimiter  # noqa: E402

KEY = "AIzaSECRETKEY-1234567890"
N = 0


def check(condition, what):
    global N
    N += 1
    assert condition, f"FAILED: {what}"
    print(f"  ok {N}: {what}")


class FakeRedis:
    """Just INCR and EXPIRE, as the limiter uses them."""
    def __init__(self):
        self.data, self.ttl = {}, {}

    def incr(self, name):
        self.data[name] = self.data.get(name, 0) + 1
        return self.data[name]

    def expire(self, name, seconds):
        self.ttl[name] = seconds


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t, self.sleeps = t, []

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds


class FakeClient:
    """Stands in for genai.Client: `models.generate_content` answers, or raises when told to."""
    def __init__(self, fail=None):
        self.fail, self.requests = fail, 0
        self.models = self

    def generate_content(self, model, contents, config):
        self.requests += 1
        if self.fail:
            raise RuntimeError(self.fail)
        return mock.Mock(text=" answer ", usage_metadata=mock.Mock(prompt_token_count=11, candidates_token_count=7))


def limiter_part():
    clock, redis = Clock(), FakeRedis()
    a = RateLimiter(redis, 3, clock=clock, sleep=clock.sleep)
    b = RateLimiter(redis, 3, clock=clock, sleep=clock.sleep)   # a second worker: same Redis, same budget
    passed = []
    for limiter in (a, b, a):
        limiter.wait()
        passed.append(clock.t)
    check(not clock.sleeps, "three requests inside the limit go through without waiting")
    for limiter in (b, a, b, a, b, a):
        limiter.wait()
        passed.append(clock.t)
    check(len(clock.sleeps) == 2 and all(0 < s <= 60.1 for s in clock.sleeps), "the 4th and the 7th request wait for the next minute")
    per_minute = {}
    for t in passed:
        per_minute[int(t // 60)] = per_minute.get(int(t // 60), 0) + 1
    check(sorted(per_minute.values()) == [3, 3, 3], f"9 requests from two workers were let through, 3 per minute ({per_minute})")
    check(all(ttl == 120 for ttl in redis.ttl.values()) and set(redis.ttl) == set(redis.data), "every counter expires by itself")
    free = RateLimiter(FakeRedis(), 0, clock=clock, sleep=clock.sleep)
    before = len(clock.sleeps)
    for _ in range(100):
        free.wait()
    check(len(clock.sleeps) == before and not free.redis.data, "a limit of 0 means no limit and no Redis use")


def engine_part():
    limiter_part()
    records, waits = [], []
    limiter = mock.Mock(wait=lambda: waits.append(1))
    with tempfile.TemporaryDirectory() as tmp, mock.patch.object(gemini, "CACHE", Path(tmp)), \
            mock.patch.object(gemini.time, "sleep"):
        g = gemini.Gemini(on_call=records.append, limiter=limiter)
        g.client, g.key = FakeClient(), KEY
        check(g.ask("q1", label="first", pause=0) == "answer", "a real call returns the answer")
        check(len(waits) == 1 and g.client.requests == 1, "the limiter was waited on once, before the request")
        r = records[-1]
        check(r == {"label": "first", "model": g.model, "cache_hit": False, "tokens_in": 11, "tokens_out": 7,
                    "seconds": r["seconds"], "error": None}, f"record of a real call, tokens from usage_metadata ({r})")
        check(g.ask("q1", label="again", pause=0) == "answer" and g.client.requests == 1, "the same ask comes from the cache")
        r = records[-1]
        check(r["cache_hit"] is True and r["tokens_in"] == r["tokens_out"] == 0 and r["label"] == "again" and r["error"] is None,
              "record of a cache hit")
        check(len(waits) == 1, "a cache hit is not rate limited")

        g.client = FakeClient(fail=f"401 invalid key {KEY} for request")
        check(g.ask("q2", label="bad", attempts=2, pause=0) is None, "a failing call returns None after its attempts")
        failed = records[-2:]
        check(len(waits) == 3 and g.client.requests == 2, "each attempt waits on the limiter")
        check(all(not x["cache_hit"] and x["error"] and x["tokens_in"] == 0 for x in failed), "each failed attempt is logged with its error")
        check(all(KEY not in str(x) and "[key]" in x["error"] for x in failed), "the key never appears in a record; it is [key]")

        long = gemini.Gemini(on_call=records.append)
        long.client, long.key = FakeClient(fail="x" * 2000 + KEY), KEY
        long.ask("q4", attempts=1, pause=0)
        check(len(records[-1]["error"]) <= 500 and KEY not in records[-1]["error"], "error text is cut to 500 characters, key still hidden")

        off = gemini.Gemini(offline=True, on_call=records.append, limiter=limiter)
        n = len(records)
        check(off.ask("not cached", label="off") is None and off.ask("q1", label="hit") == "answer", "offline: a miss is None, a hit answers")
        check(records[n]["cache_hit"] is False and "offline" in records[n]["error"] and records[n + 1]["cache_hit"] is True,
              "offline miss and hit are both logged")
        check(len(waits) == 3 and off.client is None, "offline never waits on the limiter and never connects")
        check((off.asks, off.misses) == (2, 1), "asks counts every ask, misses only the ones the cache could not answer")

        def broken(record):
            raise RuntimeError("database is down")
        h = gemini.Gemini(on_call=broken)
        h.client, h.key = FakeClient(), KEY
        check(h.ask("q5", pause=0) == "answer", "a failing logger never breaks an answer")
        plain = gemini.Gemini()
        plain.client = FakeClient()
        check(plain.ask("q3", pause=0) == "answer", "no callback and no limiter: works as before (host scripts)")
    print(f"engine part: {N} checks passed")


def stack_part(project_id, number, delete):
    sys.path.insert(0, str(REPO / "backend"))
    from redis import Redis
    from sqlalchemy import func, select, text

    from app import config
    from app.db import Session, use_dev_default
    use_dev_default()
    from app.models import Job, LlmCall, Version

    with Session() as session:
        versions = {v.number: v for v in session.scalars(select(Version).where(Version.project_id == project_id))}
        check(number in versions, f"version {number} exists")
        v = versions[number]
        job = session.scalars(select(Job).where(Job.version_id == v.id, Job.kind == "extraction").order_by(Job.created_at.desc())).first()
        check(job and job.status == "done", f"its extraction job is done ({job and job.status})")
        total = 0
        for step in ("sheets", "facts"):
            s = job.summary[step]
            rows = session.scalars(select(LlmCall).where(LlmCall.job_id == job.id, LlmCall.step == step)).all()
            hits = sum(r.cache_hit for r in rows)
            print(f"  {step}: asks {s['gemini_asks']}, llm_calls rows {len(rows)}, cache hits {hits}, misses {s['gemini_cache_misses']}")
            check(len(rows) == s["gemini_asks"] > 0, f"{step}: one llm_calls row per Gemini ask")
            check(s["gemini_cache_misses"] == 0 and hits == len(rows), f"{step}: all cache hits, cache misses = 0")
            check(all(r.error is None and r.tokens_in == 0 and r.tokens_out == 0 and r.label and r.model for r in rows),
                  f"{step}: no errors, no tokens spent, label and model set")
            check(all(r.project_id == project_id and r.version_id == v.id for r in rows), f"{step}: rows carry project and version")
            total += len(rows)
        check(session.scalar(select(func.count()).select_from(LlmCall).where(LlmCall.version_id == v.id)) == total,
              f"{total} rows for the version in all, none outside the two steps")
        check(not Redis.from_url(config.REDIS_URL).keys("fyp:gemini:rpm:*"), "cache hits left the limiter's counters untouched")

        if delete:
            check(number != 1 and len(versions) > 1, "only a temporary version (not v1) may be deleted")
            tables = session.scalars(text("select table_name from information_schema.columns where column_name = 'version_id' "
                                          "and table_schema = 'public' and table_name <> 'alembic_version'")).all()
            count = lambda t, version: session.scalar(text(f"select count(*) from {t} where version_id = :v"), {"v": version.id})
            before = {t: count(t, versions[1]) for t in tables}
            session.delete(v)
            session.commit()
            left = {t: count(t, v) for t in tables}
            check(not any(left.values()), f"nothing of the deleted version is left in {len(tables)} tables")
            check(before == {t: count(t, versions[1]) for t in tables}, f"version 1 is untouched ({before})")
            check([x.number for x in session.scalars(select(Version).where(Version.project_id == project_id))] == [1],
                  "the project has only version 1")
    print(f"stack part: {N} checks passed")


if __name__ == "__main__":
    if sys.argv[1:2] == ["stack"]:
        stack_part(sys.argv[2], int(sys.argv[3]), "delete" in sys.argv[4:])
    else:
        engine_part()
