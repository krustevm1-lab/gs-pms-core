"""add beds24 room mapping table and sync job types

Revision ID: 6bc0910ca0e1
Revises: a474d61acd8e
Create Date: 2026-08-24 11:41:41.808604

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6bc0910ca0e1'
down_revision: Union[str, Sequence[str], None] = 'a474d61acd8e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'beds24_room_mappings',
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('apartment_id', sa.String(), nullable=False),
        sa.Column('beds24_property_id', sa.Integer(), nullable=False),
        sa.Column('beds24_room_id', sa.Integer(), nullable=False),
        sa.Column('beds24_unit_id', sa.Integer(), nullable=True),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(['apartment_id'], ['apartments.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('apartment_id', name='uq_beds24_mapping_apartment'),
    )

    # Same enum-value-add pattern as bf73cbb13e98 / 0201e38bd13e - Postgres
    # enforces SyncJobType as a real native enum, autogenerate can't diff
    # enum values at all (it instead proposes rewriting the whole column,
    # which is wrong and was discarded from this migration by hand).
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TYPE syncjobtype ADD VALUE IF NOT EXISTS 'BEDS24_WEBHOOK'")
        op.execute("ALTER TYPE syncjobtype ADD VALUE IF NOT EXISTS 'BEDS24_AVAILABILITY_PUSH'")


def downgrade() -> None:
    """Downgrade schema."""
    # Postgres has no DROP VALUE - no simple reverse migration for the enum
    # additions, same accepted tradeoff as bf73cbb13e98.
    op.drop_table('beds24_room_mappings')
