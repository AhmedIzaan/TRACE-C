"""files by content hash: originals move to files/<sha256>

The sha256 column already exists. This re-hashes each stored original, copies it to files/<sha256> (once per
content), checks the copy, points the row at it and then removes the old per-file object.

Revision ID: e8b3f1a4c6d2
Revises: d7a41e9c2b30
"""
import hashlib

import sqlalchemy as sa
from alembic import op

from app import storage

revision = "e8b3f1a4c6d2"
down_revision = "d7a41e9c2b30"
branch_labels = None
depends_on = None


def upgrade():
    db = op.get_bind()
    rows = db.execute(sa.text("SELECT id, object_key, sha256 FROM files WHERE object_key IS NOT NULL")).all()
    for file_id, old_key, old_hash in rows:
        data = storage.get(old_key)
        digest = hashlib.sha256(data).hexdigest()
        new_key = storage.file_key(digest)
        if old_key == new_key:
            continue
        if not storage.exists(new_key):
            storage.put(new_key, data)
        if hashlib.sha256(storage.get(new_key)).hexdigest() != digest:   # verify before touching the row
            raise RuntimeError(f"Copy of {old_key} to {new_key} does not match")
        db.execute(sa.text("UPDATE files SET object_key = :k, sha256 = :h WHERE id = :i"),
                   {"k": new_key, "h": digest, "i": file_id})
        if digest != old_hash:
            print(f"note: sha256 of file {file_id} corrected")
        still_used = db.execute(sa.text("SELECT 1 FROM files WHERE object_key = :k LIMIT 1"), {"k": old_key}).first()
        if not still_used:
            storage.delete(old_key)


def downgrade():
    db = op.get_bind()
    rows = db.execute(sa.text("SELECT id, project_id, object_key FROM files WHERE object_key LIKE 'files/%'")).all()
    for file_id, project_id, key in rows:
        old_key = f"projects/{project_id}/files/{file_id}.pdf"
        storage.put(old_key, storage.get(key))
        db.execute(sa.text("UPDATE files SET object_key = :k WHERE id = :i"), {"k": old_key, "i": file_id})
    for key in {r[2] for r in rows}:
        storage.delete(key)
