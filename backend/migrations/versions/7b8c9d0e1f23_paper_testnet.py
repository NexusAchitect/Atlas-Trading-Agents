"""Track paper orders at the broker and tie experiments to the strategy they published."""

import sqlalchemy as sa
from alembic import op

revision = "7b8c9d0e1f23"
down_revision = "6a7b8c9d0e12"
branch_labels = None
depends_on = None

ACCOUNT_COLUMNS = (
    ("paper_currency", sa.String(8)),
    ("paper_baseline", sa.JSON()),
    ("paper_synced_at", sa.DateTime(timezone=True)),
    ("paper_reconcile_status", sa.String(12)),
    ("paper_reconcile_reasons", sa.JSON()),
    ("paper_reconciled_at", sa.DateTime(timezone=True)),
)


def upgrade():
    op.add_column("orders", sa.Column("client_order_id", sa.String(36), nullable=True))
    op.execute(
        """
        UPDATE orders
        SET client_order_id = 'atlas-' || substr(
            encode(sha256(convert_to(tenant_id || ':' || idempotency_key, 'UTF8')), 'hex'), 1, 30
        )
        """
    )
    op.alter_column("orders", "client_order_id", nullable=False)
    op.create_unique_constraint(
        "orders_tenant_id_client_order_id_key", "orders", ["tenant_id", "client_order_id"]
    )
    op.add_column("orders", sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(
        """
        UPDATE orders SET submitted_at = created_at
        WHERE mode <> 'SIMULATION' AND state IN ('SUBMITTED', 'PARTIAL', 'FILLED')
        """
    )
    op.add_column("orders", sa.Column("broker_fees", sa.JSON(), nullable=True))
    op.add_column("experiments", sa.Column("strategy_id", sa.String(36), nullable=True))
    op.execute(
        """
        UPDATE experiments SET strategy_id = result->>'strategy_id'
        WHERE EXISTS (
            SELECT 1 FROM strategy_versions
            WHERE strategy_versions.id = experiments.result->>'strategy_id'
        )
        """
    )
    op.create_foreign_key(
        "experiments_strategy_id_fkey",
        "experiments",
        "strategy_versions",
        ["strategy_id"],
        ["id"],
    )
    op.create_index("ix_experiments_strategy_id", "experiments", ["strategy_id"], unique=False)
    for name, kind in ACCOUNT_COLUMNS:
        op.add_column("broker_accounts", sa.Column(name, kind, nullable=True))


def downgrade():
    for name, _kind in reversed(ACCOUNT_COLUMNS):
        op.drop_column("broker_accounts", name)
    op.drop_index("ix_experiments_strategy_id", table_name="experiments")
    op.drop_constraint("experiments_strategy_id_fkey", "experiments", type_="foreignkey")
    op.drop_column("experiments", "strategy_id")
    op.drop_column("orders", "broker_fees")
    op.drop_column("orders", "submitted_at")
    op.drop_constraint("orders_tenant_id_client_order_id_key", "orders", type_="unique")
    op.drop_column("orders", "client_order_id")
