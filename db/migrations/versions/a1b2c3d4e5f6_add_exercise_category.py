"""add_exercise_category

Revision ID: a1b2c3d4e5f6
Revises: bc9de6b55620
Create Date: 2026-04-29 20:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = 'bc9de6b55620'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('exercises', sa.Column('category', sa.String(length=64), nullable=False, server_default='Другое'))


def downgrade() -> None:
    op.drop_column('exercises', 'category')
