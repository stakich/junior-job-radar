"""Track successful job board refreshes."""

import sqlalchemy as sa
from alembic import op


revision = "4bf1216c3897"
down_revision = "c90d118bf272"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "board_sync",
        sa.Column("source", sa.Text(), primary_key=True),
        sa.Column("board", sa.Text(), primary_key=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("board_sync")