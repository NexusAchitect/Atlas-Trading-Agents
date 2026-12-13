"""A real stop, target or time limit is an EXIT order, beside STRATEGY and FLATTEN."""

from alembic import op

revision = "9e0f1a2b3c45"
down_revision = "8c9d0e1f2a34"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("orders_purpose_check", "orders", type_="check")
    op.create_check_constraint(
        "orders_purpose_check", "orders", "purpose IN ('STRATEGY','FLATTEN','EXIT')"
    )


def downgrade():
    # The previous schema cannot name a protective exit. Drop those orders so the old check
    # can be restored; the real position they would have closed is left for the owner.
    op.execute(
        """
        DELETE FROM executions
        WHERE order_id IN (SELECT id FROM orders WHERE purpose = 'EXIT')
        """
    )
    op.execute("DELETE FROM orders WHERE purpose = 'EXIT'")
    op.drop_constraint("orders_purpose_check", "orders", type_="check")
    op.create_check_constraint(
        "orders_purpose_check", "orders", "purpose IN ('STRATEGY','FLATTEN')"
    )
