"""Load the code library seed (T2.6): `config/code_library/<code>-<edition>.yaml` into the table `code_sections`.

    python scripts/load_code_library.py            # every file
    python scripts/load_code_library.py ibc-2021   # one file (name without .yaml)
    python scripts/load_code_library.py --check    # validate only, no database

Idempotent: a second run changes nothing. Each file is checked first (schema in `config/schemas/code_library.schema.json`, plus the
rules in `backend/app/codelib.py`: summary at most 400 characters, no quotation of 8 words or more, a source note, references that
resolve); an invalid file is refused whole and nothing of it is written. Writes as the table's owner (MIGRATION_DATABASE_URL), because
the app role can only read the table. Sections that are in the table but no longer in a file are reported as stale and kept.
In the containers: docker compose run --rm --no-deps -v "$PWD/scripts:/code/scripts" api python /code/scripts/load_code_library.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine  # noqa: E402

from app import codelib, config  # noqa: E402


def main(argv):
    check_only = "--check" in argv
    names = [a for a in argv if not a.startswith("--")]
    docs = codelib.load_all()
    known = {k: {s["section"] for s in d["sections"]} for k, d in docs.items()}
    chosen = {k: d for k, d in docs.items() if not names or f"{k[0].lower()}-{k[1]}" in names}
    if not chosen:
        print("no such file:", names)
        return 2
    bad = {k: codelib.check(d, known) for k, d in chosen.items()}
    for k, problems in bad.items():
        for p in problems:
            print(f"INVALID {k[0]} {k[1]}: {p}")
    if any(bad.values()):
        return 1
    if check_only:
        print(f"{len(chosen)} files valid, {sum(len(d['sections']) for d in chosen.values())} sections")
        return 0
    engine = create_engine(config.MIGRATION_DATABASE_URL)
    total = {"inserted": 0, "updated": 0, "unchanged": 0, "stale": 0}
    with engine.begin() as conn:
        for (code, edition), doc in chosen.items():
            counts = codelib.upsert(conn, doc)
            print(f"{code} {edition}: " + ", ".join(f"{n} {k}" for k, n in counts.items()))
            for k, n in counts.items():
                total[k] += n
    print("total: " + ", ".join(f"{n} {k}" for k, n in total.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
