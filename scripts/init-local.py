"""Create ignored local configuration. Never prints secrets."""
from pathlib import Path

from cryptography.fernet import Fernet

root = Path(__file__).resolve().parents[1]
path = root / "backend/.env"
if path.exists():
    print("backend/.env already exists; preserved")
else:
    with path.open("x") as stream:
        path.chmod(0o600)
        stream.write("DATABASE_URL=postgresql+psycopg://atlas:atlas_local@localhost:5432/atlas\n")
        stream.write("ENVIRONMENT=development\nWEB_ORIGIN=http://localhost:3000\n")
        stream.write("ENCRYPTION_KEY=" + Fernet.generate_key().decode() + "\n")
    print("Created ignored backend/.env (0600)")
