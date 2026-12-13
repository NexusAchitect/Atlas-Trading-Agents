"""Store a guidance lesson's hypothesis fingerprint beside its rule.

Lock lessons stay as they are: `rule` is the expression `violated_locks` searches for
in the strategy source.
"""

import sqlalchemy as sa
from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "9e0f1a2b3c45"
branch_labels = None
depends_on = None

READABLE = "Não repetir esta hipótese sem declarar o que muda"
_MOVE = sa.text(
    """
    UPDATE lessons
    SET hypothesis_hash = rule,
        rule = :readable
    WHERE kind = 'guidance'
      AND rule ~ '^[0-9a-fA-F]{64}$'
    """
)
_RESTORE = sa.text(
    """
    UPDATE lessons
    SET rule = hypothesis_hash
    WHERE kind = 'guidance'
      AND hypothesis_hash ~ '^[0-9a-fA-F]{64}$'
    """
)


def upgrade():
    op.add_column(
        "lessons",
        sa.Column("hypothesis_hash", sa.String(64), nullable=False, server_default=sa.text("''")),
    )
    op.create_index("ix_lessons_hypothesis_hash", "lessons", ["hypothesis_hash"])
    op.get_bind().execute(_MOVE, {"readable": READABLE})


def downgrade():
    op.get_bind().execute(_RESTORE)
    op.drop_index("ix_lessons_hypothesis_hash", table_name="lessons")
    op.drop_column("lessons", "hypothesis_hash")
