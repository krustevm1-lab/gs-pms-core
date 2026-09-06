"""add secondary_password_hash to users

Revision ID: da83d8eeba9a
Revises: 5b94506a693d
Create Date: 2026-09-06 21:01:44.607490

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'da83d8eeba9a'
down_revision: Union[str, Sequence[str], None] = '5b94506a693d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("users", sa.Column("secondary_password_hash", sa.String(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "secondary_password_hash")
