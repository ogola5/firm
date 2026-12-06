"""expert knowledge no longer uses a personal leaving date: drop users.retirement_date and its audit lines

Know-how held by few people is now found from the work records alone ("Known by few").

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-07 09:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The dates were personal information kept only for this purpose: remove them and the record of setting them.
    op.execute("DELETE FROM user_audit WHERE action = 'RETIREMENT_DATE_SET'")
    with op.batch_alter_table('users') as batch:
        batch.drop_column('retirement_date')


def downgrade() -> None:
    with op.batch_alter_table('users') as batch:
        batch.add_column(sa.Column('retirement_date', sa.Date(), nullable=True))
