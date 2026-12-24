# Only controls the disposable local PostgreSQL rehearsal on port 55439.
param([Parameter(Mandatory)][ValidateSet('stall','resume','status')][string]$Action)
$root = Split-Path $PSScriptRoot -Parent
$previousPath = $env:PYTHONPATH
$previousPassword = $env:PGPASSWORD
try {
    $env:PYTHONPATH = "$root/.relay/python;$root/.venv/demo-tools"
    $env:PGPASSWORD = Get-Content -LiteralPath "$root/.relay/pgtest/password" -ErrorAction Stop
    @"
import sys
import psycopg
with psycopg.connect(host="127.0.0.1", port=55439, user="postgres", dbname="postgres", connect_timeout=3) as db:
    if sys.argv[1] != "status":
        db.execute("UPDATE relay_lab.control SET stalled=%s WHERE id", (sys.argv[1]=="stall",))
    print("Shipment output:", "stalled" if db.execute("SELECT stalled FROM relay_lab.control WHERE id").fetchone()[0] else "running")
"@ | python - $Action
} finally {
    $env:PYTHONPATH = $previousPath
    $env:PGPASSWORD = $previousPassword
}
