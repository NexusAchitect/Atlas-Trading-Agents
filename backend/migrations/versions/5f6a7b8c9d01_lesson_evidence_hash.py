"""Store hypothesis fingerprints on lessons."""

import sqlalchemy as sa
from alembic import op

revision = "5f6a7b8c9d01"
down_revision = "4e1f2a3b4c5d"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        "lessons",
        "evidence_id",
        existing_type=sa.String(36),
        type_=sa.String(64),
        existing_nullable=False,
    )


def downgrade():
    op.alter_column(
        "lessons",
        "evidence_id",
        existing_type=sa.String(64),
        type_=sa.String(36),
        existing_nullable=False,
    )
