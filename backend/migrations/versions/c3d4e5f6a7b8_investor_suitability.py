"""Store the educational suitability questionnaire beside the trading profile."""

import sqlalchemy as sa
from alembic import op

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "investor_suitability",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("raw_profile", sa.String(length=20), nullable=False),
        sa.Column("final_profile", sa.String(length=20), nullable=False),
        sa.Column("locks", sa.JSON(), nullable=False),
        sa.Column("contradictions", sa.JSON(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index(
        op.f("ix_investor_suitability_tenant_id"),
        "investor_suitability",
        ["tenant_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(op.f("ix_investor_suitability_tenant_id"), table_name="investor_suitability")
    op.drop_table("investor_suitability")
