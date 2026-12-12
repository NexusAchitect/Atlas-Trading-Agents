"""Separate paper cash and allow futures shorts."""

import sqlalchemy as sa
from alembic import op

revision = "4e1f2a3b4c5d"
down_revision = "3c9d4e5f6a71"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "broker_accounts",
        sa.Column("paper_cash", sa.Numeric(24, 8), nullable=False, server_default="100000"),
    )
    op.add_column(
        "broker_accounts",
        sa.Column("live_cash", sa.Numeric(24, 8), nullable=False, server_default="0"),
    )
    op.add_column("broker_accounts", sa.Column("pnl_day", sa.String(10), nullable=True))
    op.add_column(
        "broker_accounts",
        sa.Column("max_symbol_exposure", sa.Numeric(24, 8), nullable=True),
    )
    op.execute(
        """
        DO $$
        DECLARE r record;
        BEGIN
          FOR r IN
            SELECT c.conname
            FROM pg_constraint c
            JOIN pg_class t ON t.oid = c.conrelid
            WHERE t.relname = 'positions' AND c.contype = 'c'
              AND pg_get_constraintdef(c.oid) LIKE '%quantity%'
          LOOP
            EXECUTE format('ALTER TABLE positions DROP CONSTRAINT %I', r.conname);
          END LOOP;
        END $$;
        """
    )


def downgrade():
    op.create_check_constraint("positions_quantity_nonnegative", "positions", "quantity >= 0")
    op.drop_column("broker_accounts", "max_symbol_exposure")
    op.drop_column("broker_accounts", "pnl_day")
    op.drop_column("broker_accounts", "live_cash")
    op.drop_column("broker_accounts", "paper_cash")
