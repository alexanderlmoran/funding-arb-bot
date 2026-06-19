#!/bin/bash
# Online SQLite backup (WAL-safe). Rotates: keeps last 14 daily backups.
set -euo pipefail

REPO="/Users/alexandermoran/Desktop/Everything/Coding_Projects/funding-arb-bot"
DB="$REPO/data/funding.db"
BACKUP_DIR="$REPO/data/backups"
KEEP=14

mkdir -p "$BACKUP_DIR"

if [ ! -f "$DB" ]; then
    echo "backup_db: source db not found at $DB" >&2
    exit 1
fi

STAMP=$(date -u +%Y-%m-%d)
OUT="$BACKUP_DIR/funding.db.$STAMP"

# .backup is the SQLite online-backup API — safe with a live WAL writer.
sqlite3 "$DB" ".backup '$OUT'"

# Keep only the newest $KEEP files.
ls -1t "$BACKUP_DIR"/funding.db.* 2>/dev/null | tail -n +$((KEEP + 1)) | xargs -r rm -f

SIZE=$(du -h "$OUT" | cut -f1)
COUNT=$(ls -1 "$BACKUP_DIR"/funding.db.* | wc -l | tr -d ' ')
echo "$(date -u +%FT%TZ) backup=$OUT size=$SIZE retained=$COUNT"
