"""Market data, ledger extensions, research memory and broker modes."""

import sqlalchemy as sa
from alembic import op

revision = "3c9d4e5f6a71"
down_revision = "2b8c3d4e5f60"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        """
        DO $$
        DECLARE r record;
        BEGIN
          FOR r IN
            SELECT c.conname, c.conrelid::regclass AS tbl, pg_get_constraintdef(c.oid) AS def
            FROM pg_constraint c
            JOIN pg_class t ON t.oid = c.conrelid
            WHERE c.contype = 'c' AND (
              (t.relname IN ('broker_accounts', 'trading_agents', 'orders') AND pg_get_constraintdef(c.oid) LIKE '%SIMULATION%')
              OR (t.relname = 'orders' AND pg_get_constraintdef(c.oid) LIKE '%BUY%')
              OR (t.relname = 'orders' AND pg_get_constraintdef(c.oid) LIKE '%QUEUED%')
            )
          LOOP
            EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', r.tbl, r.conname);
          END LOOP;
        END $$;
        """
    )
    op.create_check_constraint(
        "broker_accounts_mode", "broker_accounts", "mode IN ('SIMULATION','PAPER','LIVE')"
    )
    op.create_check_constraint(
        "trading_agents_mode", "trading_agents", "mode IN ('SIMULATION','PAPER','LIVE')"
    )
    op.create_check_constraint("orders_mode", "orders", "mode IN ('SIMULATION','PAPER','LIVE')")
    op.create_check_constraint("orders_side", "orders", "side IN ('BUY','SELL')")
    op.create_check_constraint(
        "orders_state",
        "orders",
        "state IN ('QUEUED','SUBMITTED','PARTIAL','FILLED','REJECTED','CANCELLED','EXPIRED')",
    )
    op.execute("ALTER TABLE executions DROP CONSTRAINT IF EXISTS executions_order_id_key")
    op.create_index("ix_executions_order_id", "executions", ["order_id"], unique=False)
    for table, column, typedef in (
        ("broker_accounts", "max_daily_loss", sa.Numeric(24, 8)),
        ("broker_accounts", "max_drawdown", sa.Numeric(24, 8)),
        ("broker_accounts", "price_band", sa.Numeric(24, 8)),
        ("trading_agents", "stop_pct", sa.Numeric(12, 6)),
        ("trading_agents", "target_pct", sa.Numeric(12, 6)),
    ):
        op.add_column(table, sa.Column(column, typedef, nullable=True))
    op.add_column(
        "broker_accounts", sa.Column("max_orders_per_minute", sa.Integer(), nullable=True)
    )
    op.add_column(
        "broker_accounts",
        sa.Column("live_step", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "broker_accounts",
        sa.Column("equity_peak", sa.Numeric(24, 8), nullable=False, server_default="100000"),
    )
    op.add_column(
        "broker_accounts",
        sa.Column("day_pnl", sa.Numeric(24, 8), nullable=False, server_default="0"),
    )
    op.add_column("orders", sa.Column("fee", sa.Numeric(24, 8), nullable=False, server_default="0"))
    op.add_column(
        "orders",
        sa.Column("filled_quantity", sa.Numeric(24, 8), nullable=False, server_default="0"),
    )
    op.add_column(
        "orders", sa.Column("slippage_bps", sa.Numeric(12, 4), nullable=False, server_default="0")
    )
    op.add_column(
        "positions", sa.Column("realized", sa.Numeric(24, 8), nullable=False, server_default="0")
    )
    op.add_column("trading_agents", sa.Column("max_hold_bars", sa.Integer(), nullable=True))
    op.add_column(
        "strategy_versions",
        sa.Column("family", sa.String(40), nullable=False, server_default="trend"),
    )
    op.add_column(
        "strategy_versions",
        sa.Column("timeframe", sa.String(8), nullable=False, server_default="1h"),
    )
    op.alter_column("trading_agents", "symbol", type_=sa.String(32), existing_type=sa.String(16))
    op.alter_column("orders", "symbol", type_=sa.String(32), existing_type=sa.String(16))
    op.alter_column("positions", "symbol", type_=sa.String(32), existing_type=sa.String(16))
    op.create_table(
        "strategy_sources",
        sa.Column("strategy_id", sa.String(36), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["strategy_id"], ["strategy_versions.id"]),
        sa.PrimaryKeyConstraint("strategy_id"),
    )
    op.create_table(
        "recovery_codes",
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("used", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_recovery_codes_user_id", "recovery_codes", ["user_id"])
    op.create_table(
        "instruments",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("venue", sa.String(40), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("tick", sa.Numeric(24, 8), nullable=False),
        sa.Column("lot", sa.Numeric(24, 8), nullable=False),
        sa.Column("min_notional", sa.Numeric(24, 8), nullable=False),
        sa.Column("maker_fee", sa.Numeric(12, 8), nullable=False),
        sa.Column("taker_fee", sa.Numeric(12, 8), nullable=False),
        sa.Column("quote_currency", sa.String(8), nullable=False),
        sa.Column("margin_rate", sa.Numeric(12, 8), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("venue", "symbol"),
    )
    op.create_index("ix_instruments_symbol", "instruments", ["symbol"])
    op.create_table(
        "candles",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("instrument_id", sa.String(36), nullable=False),
        sa.Column("timeframe", sa.String(8), nullable=False),
        sa.Column("open_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("open", sa.Numeric(24, 8), nullable=False),
        sa.Column("high", sa.Numeric(24, 8), nullable=False),
        sa.Column("low", sa.Numeric(24, 8), nullable=False),
        sa.Column("close", sa.Numeric(24, 8), nullable=False),
        sa.Column("volume", sa.Numeric(24, 8), nullable=False),
        sa.Column("complete", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("instrument_id", "timeframe", "open_time"),
    )
    op.create_index("ix_candles_instrument_id", "candles", ["instrument_id"])
    op.create_table(
        "experiments",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("hypothesis", sa.Text(), nullable=False),
        sa.Column("hypothesis_fp", sa.String(64), nullable=False),
        sa.Column("change_note", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "hypothesis_fp"),
    )
    op.create_index("ix_experiments_tenant_id", "experiments", ["tenant_id"])
    op.create_table(
        "lessons",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("context", sa.JSON(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("cause", sa.Text(), nullable=False),
        sa.Column("rule", sa.Text(), nullable=False),
        sa.Column("evidence_id", sa.String(36), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("origin", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_lessons_tenant_id", "lessons", ["tenant_id"])
    op.create_table(
        "approvals",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("strategy_id", sa.String(36), nullable=False),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["strategy_id"], ["strategy_versions.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_approvals_tenant_id", "approvals", ["tenant_id"])
    op.create_table(
        "signal_emissions",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("agent_id", sa.String(36), nullable=False),
        sa.Column("bar_time", sa.String(40), nullable=False),
        sa.Column("side", sa.String(4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["agent_id"], ["trading_agents.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent_id", "bar_time", "side"),
    )
    op.create_index("ix_signal_emissions_tenant_id", "signal_emissions", ["tenant_id"])
    op.create_table(
        "llm_spend",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("day", sa.String(10), nullable=False),
        sa.Column("usd", sa.Numeric(12, 6), nullable=False),
        sa.Column("calls", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "day"),
    )
    op.create_table(
        "broker_credentials",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("venue", sa.String(40), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("key_cipher", sa.Text(), nullable=False),
        sa.Column("secret_cipher", sa.Text(), nullable=False),
        sa.Column("withdraw_enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "venue", "mode"),
    )
    op.create_index("ix_broker_credentials_tenant_id", "broker_credentials", ["tenant_id"])


def downgrade():
    for name in (
        "broker_credentials",
        "llm_spend",
        "signal_emissions",
        "approvals",
        "lessons",
        "experiments",
        "candles",
        "instruments",
        "recovery_codes",
        "strategy_sources",
    ):
        op.drop_table(name)
    op.drop_index("ix_executions_order_id", table_name="executions")
    op.create_unique_constraint("executions_order_id_key", "executions", ["order_id"])
    for table, column in (
        ("strategy_versions", "timeframe"),
        ("strategy_versions", "family"),
        ("trading_agents", "max_hold_bars"),
        ("trading_agents", "target_pct"),
        ("trading_agents", "stop_pct"),
        ("positions", "realized"),
        ("orders", "slippage_bps"),
        ("orders", "filled_quantity"),
        ("orders", "fee"),
        ("broker_accounts", "day_pnl"),
        ("broker_accounts", "equity_peak"),
        ("broker_accounts", "live_step"),
        ("broker_accounts", "max_orders_per_minute"),
        ("broker_accounts", "price_band"),
        ("broker_accounts", "max_drawdown"),
        ("broker_accounts", "max_daily_loss"),
    ):
        op.drop_column(table, column)
    op.alter_column("positions", "symbol", type_=sa.String(16), existing_type=sa.String(32))
    op.alter_column("orders", "symbol", type_=sa.String(16), existing_type=sa.String(32))
    op.alter_column("trading_agents", "symbol", type_=sa.String(16), existing_type=sa.String(32))
    op.drop_constraint("orders_state", "orders", type_="check")
    op.drop_constraint("orders_side", "orders", type_="check")
    op.drop_constraint("orders_mode", "orders", type_="check")
    op.drop_constraint("trading_agents_mode", "trading_agents", type_="check")
    op.drop_constraint("broker_accounts_mode", "broker_accounts", type_="check")
    op.create_check_constraint(
        "orders_state",
        "orders",
        "state IN ('QUEUED','FILLED','REJECTED','CANCELLED')",
    )
    op.create_check_constraint("orders_side", "orders", "side = 'BUY'")
    op.create_check_constraint("orders_mode", "orders", "mode = 'SIMULATION'")
    op.create_check_constraint("trading_agents_mode", "trading_agents", "mode = 'SIMULATION'")
    op.create_check_constraint("broker_accounts_mode", "broker_accounts", "mode = 'SIMULATION'")
