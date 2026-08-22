"""add DISMISSED to importitemstatus and KAMM_ITEM_DISMISSED to auditaction

Revision ID: 0201e38bd13e
Revises: 331cb8fa1ca7
Create Date: 2026-08-22 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '0201e38bd13e'
down_revision: Union[str, Sequence[str], None] = '331cb8fa1ca7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Same enum-value-add pattern as bf73cbb13e98 - Postgres enums need an
    # explicit ALTER TYPE, SQLite stores Enum columns as plain VARCHAR so
    # there's nothing to alter there.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TYPE importitemstatus ADD VALUE IF NOT EXISTS 'DISMISSED'")
        op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'KAMM_ITEM_DISMISSED'")


def downgrade() -> None:
    """Downgrade schema."""
    # Postgres has no DROP VALUE - no simple reverse migration, same
    # accepted tradeoff as bf73cbb13e98.
    pass
