"""Record whether an experiment came from a person or from the generator."""

import sqlalchemy as sa
from alembic import op

revision = "6a7b8c9d0e12"
down_revision = "5f6a7b8c9d01"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "experiments",
        sa.Column("origin", sa.String(16), nullable=False, server_default="human"),
    )


def downgrade():
    op.drop_column("experiments", "origin")
