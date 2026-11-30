"""Local operator only. Tokens are development-only and never served over HTTP."""
import json
from pathlib import Path

for path in sorted((Path(__file__).resolve().parents[1] / "backend/var/mail").glob("*.json")):
    mail = json.loads(path.read_text())
    print(f"To: {mail['to']} | purpose: {mail['purpose']} | token: {mail['token']}")
