"""Database engine and sessions. The API and the worker connect as the non-owner role `fyp_app` (DATABASE_URL), so
Postgres row-level security applies to them: every table with `jurisdiction_id` shows only the rows of the jurisdiction
set for the current transaction (`app.jurisdiction`). Migrations and backups use the owner (MIGRATION_DATABASE_URL).

The jurisdiction travels in a contextvar. A SQLAlchemy `after_begin` event copies it into the transaction
(`set_config(..., is_local=true)`), so a pooled connection never keeps it after commit or rollback. With no
jurisdiction set, no variable is set and every query returns no rows.
"""
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.orm import Session as OrmSession

from .config import DATABASE_URL

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)

# The id of the jurisdiction this request or job works for. Set by the API dependency and by the worker's run_*.
current_jurisdiction: ContextVar[str | None] = ContextVar("current_jurisdiction", default=None)


def jurisdiction_default():
    """Column default for `jurisdiction_id`: new rows belong to the current jurisdiction (never taken from a client)."""
    jurisdiction_id = current_jurisdiction.get()
    if jurisdiction_id is None:
        raise RuntimeError("No jurisdiction set: cannot write a row without one")
    return jurisdiction_id


@contextmanager
def use_jurisdiction(jurisdiction_id):
    """Work as one jurisdiction inside the block (jobs, scripts, tests)."""
    token = current_jurisdiction.set(jurisdiction_id)
    try:
        yield
    finally:
        current_jurisdiction.reset(token)


def use_dev_default():
    """For scripts and tests in dev: work as the jurisdiction named in SCRIPT_JURISDICTION, `demo` (until the process ends).
    Not used by the API, which takes the county from each request."""
    from .config import SCRIPT_JURISDICTION
    current_jurisdiction.set(jurisdiction_id_for(SCRIPT_JURISDICTION))


def jurisdiction_id_for(slug):
    """The id of the jurisdiction with this slug, or None. `jurisdictions` is readable by the app role."""
    with Session() as session:
        return session.execute(text("SELECT id FROM jurisdictions WHERE slug = :slug"), {"slug": slug}).scalar()


@event.listens_for(OrmSession, "after_begin")
def _set_jurisdiction(session, transaction, connection):
    jurisdiction_id = current_jurisdiction.get()
    if jurisdiction_id is not None:
        connection.execute(text("SELECT set_config('app.jurisdiction', :j, true)"), {"j": jurisdiction_id})


class Base(DeclarativeBase):
    pass
