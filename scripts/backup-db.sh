#!/bin/sh
# Backup of the Atlas database, including research memory. Restore is a separate drill.
set -eu
destination="${1:-var/backups/atlas.dump}"
mkdir -p "$(dirname "$destination")"
mode="${ATLAS_BACKUP_MODE:-backup}"
if [ "${ATLAS_BACKUP_EXECUTE:-0}" != "1" ]; then
  if [ "$mode" = "restore" ]; then
    echo "dry-run pg_restore --clean --if-exists --dbname \"\$DATABASE_URL\" $destination"
  else
    echo "dry-run pg_dump --format custom --file $destination"
  fi
  exit 0
fi
if [ "$mode" = "restore" ]; then
  pg_restore --clean --if-exists --dbname "${DATABASE_URL:?DATABASE_URL is required}" "$destination"
  echo "restored $destination"
  exit 0
fi
pg_dump --format custom --file "$destination" --dbname "${DATABASE_URL:?DATABASE_URL is required}"
echo "wrote $destination"
