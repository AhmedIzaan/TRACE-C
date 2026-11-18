from alembic import context
from sqlalchemy import create_engine

from app import models  # noqa: F401  (registers tables)
from app.config import MIGRATION_DATABASE_URL
from app.db import Base

# Migrations run as the table owner (MIGRATION_DATABASE_URL), not as the app role.
engine = create_engine(MIGRATION_DATABASE_URL)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
