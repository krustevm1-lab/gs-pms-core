"""add USER_ACCESS_TOGGLED to auditaction enum

Revision ID: bf73cbb13e98
Revises: e6fb25da767a
Create Date: 2026-08-17 13:53:55.505450

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'bf73cbb13e98'
down_revision: Union[str, Sequence[str], None] = 'e6fb25da767a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Postgres enforces AuditAction as a real native enum type - adding a
    # new Python enum member doesn't touch the existing DB type on its own,
    # and Alembic's autogenerate doesn't diff enum values at all (this had
    # to be hand-written). SQLite stores Enum columns as plain VARCHAR with
    # no real type to alter, so this only applies to Postgres.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'USER_ACCESS_TOGGLED'")


def downgrade() -> None:
    """Downgrade schema."""
    # Postgres has no DROP VALUE - removing an enum value means rebuilding
    # the type and rewriting the column, not a simple reverse migration.
    # Left as a no-op, same tradeoff already accepted for the server_default
    # columns nearby that also don't have a real downgrade path.
    pass
