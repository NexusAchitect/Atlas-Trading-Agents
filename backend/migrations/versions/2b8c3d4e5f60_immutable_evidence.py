"""Append-only evidence and immutable strategy identity."""

from alembic import op

revision = "2b8c3d4e5f60"
down_revision = "1ab5a5c4d217"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE FUNCTION atlas_audit_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'Audit evidence is append-only'; END;
    $$;
    CREATE TRIGGER audit_immutable BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION atlas_audit_immutable();
    CREATE FUNCTION atlas_strategy_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Retire a strategy instead of deleting it'; END IF;
      IF ROW(OLD.id, OLD.name, OLD.version, OLD.code_hash, OLD.simulation_only, OLD.description)
         IS DISTINCT FROM ROW(NEW.id, NEW.name, NEW.version, NEW.code_hash, NEW.simulation_only, NEW.description)
      THEN RAISE EXCEPTION 'Create a new strategy version'; END IF;
      RETURN NEW;
    END;
    $$;
    CREATE TRIGGER strategy_immutable BEFORE UPDATE OR DELETE ON strategy_versions
    FOR EACH ROW EXECUTE FUNCTION atlas_strategy_immutable();
    """)


def downgrade():
    op.execute("DROP TRIGGER strategy_immutable ON strategy_versions")
    op.execute("DROP FUNCTION atlas_strategy_immutable()")
    op.execute("DROP TRIGGER audit_immutable ON audit_events")
    op.execute("DROP FUNCTION atlas_audit_immutable()")
