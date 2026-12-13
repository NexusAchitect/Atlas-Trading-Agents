"""Live capital in steps: one position per book, the live book, step proposals, order reasons."""

import sqlalchemy as sa
from alembic import op

revision = "8c9d0e1f2a34"
down_revision = "7b8c9d0e1f23"
branch_labels = None
depends_on = None

MODES = "('SIMULATION','PAPER','LIVE')"
ACCOUNT_COLUMNS = (
    ("live_currency", sa.String(8)),
    ("live_baseline", sa.JSON()),
    ("live_synced_at", sa.DateTime(timezone=True)),
    ("live_reconcile_status", sa.String(12)),
    ("live_reconcile_reasons", sa.JSON()),
    ("live_reconciled_at", sa.DateTime(timezone=True)),
    ("live_step_started_at", sa.DateTime(timezone=True)),
)
APPROVAL_COLUMNS = (
    ("step", sa.Integer()),
    ("evidence", sa.JSON()),
    ("decided_at", sa.DateTime(timezone=True)),
    ("decided_by", sa.String(36)),
)


def upgrade():
    op.add_column(
        "positions",
        sa.Column("mode", sa.String(20), nullable=False, server_default="SIMULATION"),
    )
    # No order was ever sent with real money before this revision, so an existing position is
    # never LIVE: it belongs to the book of the last fill of that agent and symbol.
    op.execute(
        """
        UPDATE positions SET mode = COALESCE(
            (
                SELECT orders.mode FROM orders
                JOIN executions ON executions.order_id = orders.id
                WHERE orders.tenant_id = positions.tenant_id
                  AND orders.agent_id = positions.agent_id
                  AND orders.symbol = positions.symbol
                  AND orders.mode <> 'LIVE'
                ORDER BY executions.created_at DESC
                LIMIT 1
            ),
            'SIMULATION'
        )
        """
    )
    op.alter_column("positions", "mode", server_default=None)
    op.drop_constraint("positions_tenant_id_agent_id_symbol_key", "positions", type_="unique")
    op.create_unique_constraint(
        "positions_tenant_id_agent_id_symbol_mode_key",
        "positions",
        ["tenant_id", "agent_id", "symbol", "mode"],
    )
    op.create_check_constraint("positions_mode_check", "positions", f"mode IN {MODES}")

    op.add_column(
        "orders",
        sa.Column("purpose", sa.String(12), nullable=False, server_default="STRATEGY"),
    )
    op.alter_column("orders", "purpose", server_default=None)
    op.create_check_constraint(
        "orders_purpose_check", "orders", "purpose IN ('STRATEGY','FLATTEN')"
    )
    op.add_column("orders", sa.Column("reasons", sa.JSON(), nullable=True))
    op.add_column("orders", sa.Column("reason_detail", sa.String(300), nullable=True))
    op.execute(
        """
        UPDATE orders
        SET reasons = audit_events.payload->'reasons',
            reason_detail = left(audit_events.payload->>'detail', 300)
        FROM audit_events
        WHERE audit_events.kind = 'order.rejected'
          AND audit_events.tenant_id = orders.tenant_id
          AND audit_events.payload->>'order_id' = orders.id
          AND orders.state = 'REJECTED'
        """
    )

    for name, kind in ACCOUNT_COLUMNS:
        op.add_column("broker_accounts", sa.Column(name, kind, nullable=True))

    op.add_column(
        "approvals",
        sa.Column("status", sa.String(12), nullable=False, server_default="CONFIRMED"),
    )
    op.alter_column("approvals", "status", server_default=None)
    for name, kind in APPROVAL_COLUMNS:
        op.add_column("approvals", sa.Column(name, kind, nullable=True))
    # An approval given while nothing could be sent does not authorize real money now. It is
    # kept for the record but no longer in force; the strategy waits for a new decision.
    op.execute("UPDATE approvals SET status = 'VOID' WHERE decision = 'APPROVE_LIVE'")
    op.execute(
        "UPDATE strategy_versions SET status = 'candidate' "
        "WHERE status IN ('live_min', 'live_scaled')"
    )


def downgrade():
    # The older code reads any APPROVE_LIVE row as an approval in force, so a revoked or void
    # one and the step proposals must not survive the columns that tell them apart. A strategy
    # that was trading real money goes back to waiting for a decision.
    op.execute("DELETE FROM approvals WHERE status <> 'CONFIRMED' OR decision = 'APPROVE_STEP'")
    op.execute("UPDATE strategy_versions SET status = 'candidate' WHERE status = 'live_scaled'")
    for name, _kind in reversed(APPROVAL_COLUMNS):
        op.drop_column("approvals", name)
    op.drop_column("approvals", "status")

    for name, _kind in reversed(ACCOUNT_COLUMNS):
        op.drop_column("broker_accounts", name)

    op.drop_column("orders", "reason_detail")
    op.drop_column("orders", "reasons")
    op.drop_constraint("orders_purpose_check", "orders", type_="check")
    op.drop_column("orders", "purpose")

    # One row per agent and symbol again: the books are added up into the oldest row. The
    # older schema cannot tell a real position from a paper one, so close the real positions
    # before downgrading: upgrading again labels every surviving row as not LIVE.
    op.execute(
        """
        WITH merged AS (
            SELECT tenant_id, agent_id, symbol, min(id) AS keep,
                   sum(quantity) AS quantity, sum(cost) AS cost, sum(realized) AS realized
            FROM positions
            GROUP BY tenant_id, agent_id, symbol
            HAVING count(*) > 1
        )
        UPDATE positions
        SET quantity = merged.quantity, cost = merged.cost, realized = merged.realized
        FROM merged WHERE positions.id = merged.keep
        """
    )
    op.execute(
        """
        DELETE FROM positions
        USING (
            SELECT tenant_id, agent_id, symbol, min(id) AS keep
            FROM positions
            GROUP BY tenant_id, agent_id, symbol
            HAVING count(*) > 1
        ) AS merged
        WHERE positions.tenant_id = merged.tenant_id
          AND positions.agent_id = merged.agent_id
          AND positions.symbol = merged.symbol
          AND positions.id <> merged.keep
        """
    )
    op.drop_constraint("positions_mode_check", "positions", type_="check")
    op.drop_constraint("positions_tenant_id_agent_id_symbol_mode_key", "positions", type_="unique")
    op.create_unique_constraint(
        "positions_tenant_id_agent_id_symbol_key", "positions", ["tenant_id", "agent_id", "symbol"]
    )
    op.drop_column("positions", "mode")
