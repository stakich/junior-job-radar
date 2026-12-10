"""Defer job analysis after an Ollama timeout."""

import sqlalchemy as sa
from alembic import op


revision = "7d2e9a41c5b0"
down_revision = "4bf1216c3897"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "job_analysis_failure",
        sa.Column("retry_after", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("job_analysis_failure", "retry_after")
