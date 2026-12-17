"""add nullable classifier_model_version column for V4 traceability

Revision ID: 9b0c1d2e3f4a
Revises: 8a9b0c1d2e3f
Create Date: 2026-12-18

"""
from alembic import op
import sqlalchemy as sa


revision = '9b0c1d2e3f4a'
down_revision = '8a9b0c1d2e3f'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('issues', sa.Column('classifier_model_version', sa.String(length=64), nullable=True))
    op.create_index('ix_issues_classifier_model_version', 'issues', ['classifier_model_version'])
    op.add_column('events', sa.Column('classifier_model_version', sa.String(length=64), nullable=True))
    op.create_index('ix_events_classifier_model_version', 'events', ['classifier_model_version'])


def downgrade() -> None:
    op.drop_index('ix_events_classifier_model_version', table_name='events')
    op.drop_column('events', 'classifier_model_version')
    op.drop_index('ix_issues_classifier_model_version', table_name='issues')
    op.drop_column('issues', 'classifier_model_version')
