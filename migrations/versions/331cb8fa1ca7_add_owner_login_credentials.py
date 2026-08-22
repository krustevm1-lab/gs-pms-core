"""add owner login credentials

Revision ID: 331cb8fa1ca7
Revises: 357956a4b0ed
Create Date: 2026-08-21 12:38:20.086722

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '331cb8fa1ca7'
down_revision: Union[str, Sequence[str], None] = '357956a4b0ed'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # batch mode: SQLite can't ADD a column with a UNIQUE constraint (or add
    # a unique constraint at all) via plain ALTER TABLE, only recreate the
    # table. server_default=true so existing Owner rows (none of which have
    # a login yet) don't violate NOT NULL - they're just not login-enabled.
    with op.batch_alter_table('owners') as batch_op:
        batch_op.add_column(sa.Column('username', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('password_hash', sa.String(), nullable=True))
        batch_op.add_column(
            sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true())
        )
        batch_op.create_unique_constraint('uq_owners_username', ['username'])


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('owners') as batch_op:
        batch_op.drop_constraint('uq_owners_username', type_='unique')
        batch_op.drop_column('active')
        batch_op.drop_column('password_hash')
        batch_op.drop_column('username')
