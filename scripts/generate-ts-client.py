"""Generate web/lib/generated.ts from packages/contracts/openapi.json."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / "web/node_modules/.bin/openapi-typescript"
SPEC = ROOT / "packages/contracts/openapi.json"
TARGET = ROOT / "web/lib/generated.ts"

if not BINARY.exists():
    sys.exit("openapi-typescript is not installed. Run npm install in web/.")

subprocess.run([str(BINARY), str(SPEC), "-o", str(TARGET)], check=True)
