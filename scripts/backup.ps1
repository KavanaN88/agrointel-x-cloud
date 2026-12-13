# Windows PowerShell: creates a full backup inside the api container and copies it to .\backups-export\
param([ValidateSet("database","files","full")][string]$Kind = "full")
New-Item -ItemType Directory -Force backups-export | Out-Null
$py = "import sys; sys.path.insert(0,'/app')`nfrom app.db import init_pool; init_pool()`nfrom app.cloud import backup`nr = backup.start('$Kind','manual',None,wait=True)`nprint(r['status'], r['filename'], r['verified_ok'], r['error'] or '')"
$out = $py | docker compose exec -T api python -
$out
$name = ($out -split " ")[1]
docker compose cp "api:/app/backups/$name" "backups-export/$name"
Write-Host "Copied to backups-export\$name  (keep a copy on another drive: a backup on the same disk is not a safe copy)"
