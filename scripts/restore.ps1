# Windows PowerShell: restore the data from a backup made by this installation. DESTRUCTIVE.
# Easiest and safest: use the Cloud Control Center -> Backup & Recovery -> Restore (it verifies the archive and takes a safety backup first).
param([Parameter(Mandatory=$true)][string]$Archive)
if (-not (Test-Path $Archive)) { Write-Host "File not found"; exit 1 }
$a = Read-Host "This REPLACES the current data. Type RESTORE to continue"
if ($a -ne "RESTORE") { Write-Host "Cancelled."; exit 1 }
$name = Split-Path $Archive -Leaf
docker compose cp $Archive "api:/app/backups/$name"
$py = "import sys; sys.path.insert(0,'/app')`nfrom app.db import init_pool, q_one; init_pool()`nfrom app.cloud import backup`nrow = q_one('SELECT id FROM cloud_backups WHERE filename=%s', ('$name',))`nif not row: sys.exit('Archive is not registered in the backup list.')`nr = backup.start_restore(str(row['id']),'RESTORE',None,wait=True)`nprint(r['status'], r['error'] or '')"
$py | docker compose exec -T api python -
