"""add action_password_hash to users

Revision ID: c1b8fd40ca7b
Revises: 6f7ba0fe579a
Create Date: 2026-09-06 12:52:41.738680

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c1b8fd40ca7b'
down_revision: Union[str, Sequence[str], None] = '6f7ba0fe579a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("users", sa.Column("action_password_hash", sa.String(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "action_password_hash")
