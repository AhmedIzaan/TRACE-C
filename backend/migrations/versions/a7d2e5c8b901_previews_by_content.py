"""previews by content: previews/<file sha256>/<n>.jpg

Each page preview is copied to its content key (once per file content), the page row is pointed at it, and the old
per-file objects are removed.

Revision ID: a7d2e5c8b901
Revises: f1c92a7b3d54
"""
import sqlalchemy as sa
from alembic import op

from app import storage

revision = "a7d2e5c8b901"
down_revision = "f1c92a7b3d54"
branch_labels = None
depends_on = None


def upgrade():
    db = op.get_bind()
    rows = db.execute(sa.text("SELECT p.id, p.number, p.preview_key, f.sha256 FROM pages p JOIN files f ON f.id = p.file_id "
                              "WHERE p.preview_key LIKE 'projects/%'")).all()
    old_keys = set()
    for page_id, number, old_key, sha in rows:
        new_key = f"previews/{sha}/{number}.jpg"
        if not storage.exists(new_key):
            storage.put(new_key, storage.get(old_key), "image/jpeg")
        db.execute(sa.text("UPDATE pages SET preview_key = :k WHERE id = :i"), {"k": new_key, "i": page_id})
        old_keys.add(old_key)
    for key in old_keys:
        storage.delete(key)


def downgrade():
    db = op.get_bind()
    rows = db.execute(sa.text("SELECT p.id, p.number, p.project_id, p.file_id, p.preview_key FROM pages p "
                              "WHERE p.preview_key LIKE 'previews/%'")).all()
    for page_id, number, project_id, file_id, key in rows:
        old_key = f"projects/{project_id}/previews/{file_id}/{number}.jpg"
        storage.put(old_key, storage.get(key), "image/jpeg")
        db.execute(sa.text("UPDATE pages SET preview_key = :k WHERE id = :i"), {"k": old_key, "i": page_id})
    for key in {r[4] for r in rows}:
        storage.delete(key)
