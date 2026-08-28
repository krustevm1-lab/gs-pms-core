"""add beds24 health check sync job type

Revision ID: 6f7ba0fe579a
Revises: 6bc0910ca0e1
Create Date: 2026-08-28 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6f7ba0fe579a'
down_revision: Union[str, Sequence[str], None] = '6bc0910ca0e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Same enum-value-add pattern as 6bc0910ca0e1 - Postgres enforces
    # SyncJobType as a real native enum, autogenerate can't diff enum values.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TYPE syncjobtype ADD VALUE IF NOT EXISTS 'BEDS24_HEALTH_CHECK'")


def downgrade() -> None:
    """Downgrade schema."""
    # Postgres has no DROP VALUE - no simple reverse migration for the enum
    # addition, same accepted tradeoff as 6bc0910ca0e1.
    pass
