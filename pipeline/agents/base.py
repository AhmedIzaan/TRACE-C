"""What an agent is and what it returns (docs/AGENTS.md §2-4). No web or database code here: an agent reads
plain dicts through `ctx` and returns findings."""
import hashlib
from dataclasses import dataclass, field

SEVERITIES = ("issue", "possible", "info")


def fingerprint(kind, keys):
    """sha1 of `kind|key1|key2...`. Keys are meaningful values (sheet numbers, detail labels, fact topics,
    report numbers), never ids, page indexes or boxes. Each key is stripped, upper-cased, spaces collapsed."""
    parts = [" ".join(str(k).split()).upper() for k in keys]
    return hashlib.sha1("|".join([kind, *parts]).encode("utf-8")).hexdigest()


@dataclass
class Finding:
    """One finding as an agent makes it. `keys` feed the fingerprint; evidence items are
    `{document_id, page_id, box, quote, source, role}`. `discipline` defaults to the agent's."""
    kind: str
    severity: str
    sentence: str
    evidence: list
    keys: list
    discipline: str | None = None
    code_ref: dict | None = None
    group_key: str | None = None
    info: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.severity not in SEVERITIES:
            raise ValueError(f"severity must be one of {SEVERITIES}, not {self.severity!r}")

    @property
    def fingerprint(self):
        return fingerprint(self.kind, self.keys)


class Agent:
    """Subclass, set the four fields, implement `run`, and add the class to `REGISTRY` in `__init__.py`."""
    id: str = ""
    version: str = "1"           # bump when output can change
    discipline: str = ""         # structural | geotech | building | completeness
    config_schema: dict = {}     # what a template may set (JSON Schema)

    def run(self, ctx, config) -> list[Finding]:
        raise NotImplementedError
