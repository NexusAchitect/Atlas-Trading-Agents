"""Create a source-only ZIP with per-file hashes; excludes secrets and runtime data."""
import hashlib
import json
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
output = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else root.parent / "atlas-trading-reconstruido.zip"
skip_dirs = {".git", ".venv", "node_modules", ".next", "var", "test-results", "playwright-report", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
allow_roots = {"backend", "web", "docs", "scripts", "packages", "infra", ".github"}
allow_files = {"README.md", ".gitignore", "compose.yaml", "RECONSTRUCTION.json"}
files = {}
for file in sorted(root.rglob("*")):
    rel = file.relative_to(root)
    if any(part in skip_dirs for part in rel.parts):
        continue
    if len(rel.parts) == 1 and file.name not in allow_files:
        continue
    if len(rel.parts) > 1 and rel.parts[0] not in allow_roots:
        continue
    if file.is_symlink():
        raise RuntimeError(f"Refusing symbolic link {rel}")
    if not file.is_file() or file.suffix in {".pyc", ".zip", ".tsbuildinfo"}:
        continue
    if file.name.startswith(".env") and file.name != ".env.example":
        continue
    files[rel.as_posix()] = hashlib.sha256(file.read_bytes()).hexdigest()
assert "backend/app/main.py" in files and "web/app/page.tsx" in files
assert "backend/uv.lock" in files and "web/package-lock.json" in files
manifest = {"format": 1, "reconstruction": True, "files": files, "excluded": sorted(skip_dirs | {".env", "*.pyc", "*.tsbuildinfo"})}
output.parent.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
    for name in files:
        archive.write(root / name, "atlas-trading/" + name)
    archive.writestr("atlas-trading/MANIFEST.json", json.dumps(manifest, indent=2) + "\n")
with zipfile.ZipFile(output) as archive:
    assert archive.testzip() is None
    for name, digest in files.items():
        assert hashlib.sha256(archive.read("atlas-trading/" + name)).hexdigest() == digest
    for name in archive.namelist():
        assert not name.startswith("/") and ".." not in Path(name).parts
        assert not (Path(name).name.startswith(".env") and Path(name).name != ".env.example")
checksum = hashlib.sha256(output.read_bytes()).hexdigest()
output.with_suffix(".zip.sha256").write_text(checksum + "  " + output.name + "\n")
print(json.dumps({"path": str(output), "files": len(files) + 1, "bytes": output.stat().st_size, "sha256": checksum, "crc_and_file_hashes_verified": True}))
