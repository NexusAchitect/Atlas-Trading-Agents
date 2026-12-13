"""Record whether an order price came from the market or from the owner."""

import sqlalchemy as sa
from alembic import op

revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "orders",
        sa.Column("priced_by", sa.String(8), nullable=False, server_default="market"),
    )
    op.create_check_constraint(
        "orders_priced_by_check", "orders", "priced_by IN ('market','owner')"
    )


def downgrade():
    op.drop_constraint("orders_priced_by_check", "orders", type_="check")
    op.drop_column("orders", "priced_by")
