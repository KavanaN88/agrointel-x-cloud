#!/usr/bin/env sh
# Creates a full backup (database + uploaded files) inside the running api container and copies it to ./backups-export/ on this computer.
# Usage: scripts/backup.sh [database|files|full]
set -e
KIND="${1:-full}"
mkdir -p backups-export
OUT=$(docker compose exec -T api python -c "
import sys; sys.path.insert(0,'/app')
from app.db import init_pool; init_pool()
from app.cloud import backup
r = backup.start('$KIND','manual',None,wait=True)
print(r['status'], r['filename'], r['verified_ok'], r['error'] or '')
")
echo "$OUT"
NAME=$(echo "$OUT" | awk '{print $2}')
docker compose cp "api:/app/backups/$NAME" "backups-export/$NAME"
echo "Copied to backups-export/$NAME  (keep a copy on another drive: a backup on the same disk is not a safe copy)"
