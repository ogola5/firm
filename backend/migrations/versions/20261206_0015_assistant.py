"""assistant: each question, its answer, the records it came from, and feedback

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-06 09:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'assistant_questions',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('user_id', sa.String(), nullable=False, index=True),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False, server_default=''),
        sa.Column('sources', sa.Text(), nullable=False, server_default='[]'),
        sa.Column('used_ai', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('model', sa.String(), nullable=False, server_default=''),
        sa.Column('error', sa.Text(), nullable=False, server_default=''),
        sa.Column('helpful', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True, index=True),
    )


def downgrade() -> None:
    op.drop_table('assistant_questions')
