#!/usr/bin/env sh
# Restores a backup archive. DESTRUCTIVE: replaces the current database and files. A safety backup is taken first.
# Usage: scripts/restore.sh backups-export/agriagent-full-....tar.gz
set -e
[ -f "$1" ] || { echo "Usage: $0 <backup .tar.gz>"; exit 1; }
printf 'This REPLACES the current data. Type RESTORE to continue: '; read A
[ "$A" = "RESTORE" ] || { echo "Cancelled."; exit 1; }
NAME=$(basename "$1")
docker compose cp "$1" "api:/app/backups/$NAME"
docker compose exec -T api python -c "
import sys; sys.path.insert(0,'/app')
from app.db import init_pool, q_one; init_pool()
from app.cloud import backup
row = q_one('SELECT id FROM cloud_backups WHERE filename=%s', ('$NAME',))
if not row: sys.exit('This archive is not registered in the backup list. Restore it from the Cloud Control Center (Backup & Recovery) or copy it from a backup made by this installation.')
r = backup.start_restore(str(row['id']),'RESTORE',None,wait=True)
print(r['status'], r['error'] or '')
"
