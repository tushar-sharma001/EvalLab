"""Store supplied retrieval traces and relevance labels.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("test_cases", sa.Column("retrieved_context", sa.JSON(), nullable=True))
    op.add_column("test_cases", sa.Column("relevant_document_ids", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("test_cases", "relevant_document_ids")
    op.drop_column("test_cases", "retrieved_context")
