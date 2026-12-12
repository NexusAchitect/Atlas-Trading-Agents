import os
import subprocess

MEMORY_TABLES = (
    "experiments",
    "lessons",
    "approvals",
    "strategy_sources",
    "candles",
    "instruments",
    "broker_credentials",
    "recovery_codes",
)


def backup_plan(database_url: str, destination: str) -> list[str]:
    return ["pg_dump", "--format", "custom", "--file", destination, "--dbname", database_url]


def restore_plan(dump_path: str, database_url: str) -> list[str]:
    return ["pg_restore", "--clean", "--if-exists", "--dbname", database_url, dump_path]


def drill(database_url: str = "postgresql://atlas@localhost/atlas") -> dict:
    return {
        "backup": backup_plan(database_url, "var/backups/atlas.dump"),
        "restore": restore_plan("var/backups/atlas.dump", database_url),
        "tables": list(MEMORY_TABLES),
        "executed": False,
    }


def run_drill(database_url: str, destination: str = "var/backups/atlas.dump") -> dict:
    plan = drill(database_url)
    plan["backup"] = backup_plan(database_url, destination)
    plan["restore"] = restore_plan(destination, database_url)
    if os.environ.get("ATLAS_BACKUP_EXECUTE") != "1":
        return plan
    subprocess.run(plan["backup"], check=False)  # noqa: S603
    plan["executed"] = True
    return plan
