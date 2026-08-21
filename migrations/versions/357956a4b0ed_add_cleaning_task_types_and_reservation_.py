"""add cleaning task types and reservation times

Revision ID: 357956a4b0ed
Revises: c77ce65038d5
Create Date: 2026-08-21 11:07:02.105660

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '357956a4b0ed'
down_revision: Union[str, Sequence[str], None] = 'c77ce65038d5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('reservations', sa.Column('check_in_time', sa.Time(), nullable=True))
    op.add_column('reservations', sa.Column('check_out_time', sa.Time(), nullable=True))

    # batch_alter_table's ADD COLUMN doesn't trigger the usual "create the
    # enum type first" hook on Postgres (that only fires for plain
    # op.add_column, not the batch-mode path) - create it explicitly, then
    # tell the column not to try again via create_type=False. SQLite has no
    # real enum type, so this is a no-op there.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        sa.Enum('ARRIVAL', 'DEPARTURE', 'INTERIM', name='cleaningtasktype').create(bind, checkfirst=True)

    # task_type/task_date start nullable so existing rows (real cleaners
    # haven't used this yet, but Manager/Admin already have via the
    # authenticated page) don't violate NOT NULL before the backfill below
    # runs. batch mode: SQLite can't ALTER a column to NOT NULL or swap a
    # unique constraint in place, only recreate the table.
    with op.batch_alter_table('cleaning_tasks') as batch_op:
        batch_op.add_column(
            sa.Column(
                'task_type',
                sa.Enum('ARRIVAL', 'DEPARTURE', 'INTERIM', name='cleaningtasktype', create_type=False),
                nullable=True,
            )
        )
        batch_op.add_column(sa.Column('task_date', sa.Date(), nullable=True))

    # Every existing row predates this feature, so it was always implicitly
    # a checkout task for its reservation's check-out date.
    op.execute(
        """
        UPDATE cleaning_tasks
        SET task_type = 'DEPARTURE',
            task_date = (
                SELECT reservations.check_out FROM reservations
                WHERE reservations.id = cleaning_tasks.reservation_id
            )
        """
    )

    with op.batch_alter_table('cleaning_tasks') as batch_op:
        batch_op.alter_column('task_type', nullable=False)
        batch_op.alter_column('task_date', nullable=False)
        batch_op.drop_constraint('uq_cleaning_task_reservation', type_='unique')
        batch_op.create_unique_constraint(
            'uq_cleaning_task_reservation_type', ['reservation_id', 'task_type']
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('cleaning_tasks') as batch_op:
        batch_op.drop_constraint('uq_cleaning_task_reservation_type', type_='unique')
        batch_op.create_unique_constraint('uq_cleaning_task_reservation', ['reservation_id'])
        batch_op.drop_column('task_date')
        batch_op.drop_column('task_type')

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        sa.Enum(name='cleaningtasktype').drop(bind, checkfirst=True)

    op.drop_column('reservations', 'check_out_time')
    op.drop_column('reservations', 'check_in_time')
