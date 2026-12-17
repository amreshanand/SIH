"""add classification_json metadata column to issues and events

Revision ID: 8a9b0c1d2e3f
Revises: 7a8b9c0d1e2f
Create Date: 2026-12-17

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = '8a9b0c1d2e3f'
down_revision = '7a8b9c0d1e2f'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('issues', sa.Column('classification_json', JSONB, nullable=True))
    op.add_column('events', sa.Column('classification_json', JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column('events', 'classification_json')
    op.drop_column('issues', 'classification_json')
