"""sketch guides

#527, #530, ADR 0015: a workflow's kind (verified, sketch, hybrid), its confidence level and sources; a step
drawn on a sketch screen; the `guide` run kind; and the guides table, which keeps a guide request, what was
found for it and the screens drawn. Existing workflows are verified.

Revision ID: 6b1e4d9a2c70
Revises: 3d7f2a9c1e58
Create Date: 2026-12-02 23:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6b1e4d9a2c70"
down_revision: str | Sequence[str] | None = "3d7f2a9c1e58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("workflows", sa.Column("kind", sa.Text(), server_default="verified", nullable=False))
    op.add_column("workflows", sa.Column("confidence_level", sa.Text(), nullable=True))
    op.add_column(
        "workflows", sa.Column("sources", JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False)
    )
    op.create_check_constraint(
        op.f("ck_workflows_kind"), "workflows", "kind IN ('verified', 'sketch', 'hybrid')"
    )
    op.create_check_constraint(
        op.f("ck_workflows_confidence_level"), "workflows", "confidence_level IN ('high', 'medium')"
    )
    op.add_column(
        "workflow_steps", sa.Column("sketch", sa.Boolean(), server_default=sa.text("false"), nullable=False)
    )
    op.drop_constraint(op.f("ck_runs_kind"), "runs", type_="check")
    op.create_check_constraint(
        op.f("ck_runs_kind"), "runs", "kind IN ('task', 'reverify', 'do_it', 'sign_in', 'guide')"
    )
    op.create_table(
        "guides",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("request", JSONB, nullable=False),
        sa.Column("source", JSONB, nullable=True),
        sa.Column("confidence_level", sa.Text(), nullable=True),
        sa.Column("draft", JSONB, nullable=True),
        sa.Column("screens", JSONB, nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("llm_calls", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_guides_run_id_runs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_guides_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_guides")),
        sa.UniqueConstraint("run_id", name=op.f("uq_guides_run_id")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("guides")
    op.execute("DELETE FROM runs WHERE kind = 'guide'")
    op.drop_constraint(op.f("ck_runs_kind"), "runs", type_="check")
    op.create_check_constraint(
        op.f("ck_runs_kind"), "runs", "kind IN ('task', 'reverify', 'do_it', 'sign_in')"
    )
    op.drop_column("workflow_steps", "sketch")
    op.drop_constraint(op.f("ck_workflows_confidence_level"), "workflows", type_="check")
    op.drop_constraint(op.f("ck_workflows_kind"), "workflows", type_="check")
    op.drop_column("workflows", "sources")
    op.drop_column("workflows", "confidence_level")
    op.drop_column("workflows", "kind")
