"""add KAMM_ITEM_REOPENED to auditaction

Revision ID: a474d61acd8e
Revises: 0201e38bd13e
Create Date: 2026-08-22 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'a474d61acd8e'
down_revision: Union[str, Sequence[str], None] = '0201e38bd13e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Same enum-value-add pattern as bf73cbb13e98 / 0201e38bd13e.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'KAMM_ITEM_REOPENED'")


def downgrade() -> None:
    """Downgrade schema."""
    # Postgres has no DROP VALUE - no simple reverse migration.
    pass
