"""Store manual reviews separately from metric scores.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "human_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("result_id", sa.String(36), sa.ForeignKey("evaluation_results.id"), nullable=False),
        sa.Column("reviewer_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("verdict", sa.String(20), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("result_id", "reviewer_user_id"),
        sa.CheckConstraint("verdict IN ('correct','incorrect','uncertain','requires_review')"),
    )
    op.create_index("ix_human_reviews_result_id", "human_reviews", ["result_id"])


def downgrade():
    op.drop_table("human_reviews")
