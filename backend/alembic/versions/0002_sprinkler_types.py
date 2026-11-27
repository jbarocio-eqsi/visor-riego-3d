"""Asignaciones de tipos de aspersor."""

import sqlalchemy as sa

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sprinkler_types",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scope", sa.String(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("tipo", sa.String(), nullable=False),
        sa.UniqueConstraint("project_id", "scope", "key"),
    )


def downgrade() -> None:
    op.drop_table("sprinkler_types")
