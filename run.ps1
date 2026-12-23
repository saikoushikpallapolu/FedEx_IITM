param([int]$Port = 8080, [switch]$Refresh)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$deps = Join-Path $PSScriptRoot ".relay/python"
$stamp = Join-Path $deps "lock.sha256"
$hash = (Get-FileHash requirements.lock).Hash + (python -c "import sys; print(sys.implementation.cache_tag)")
if ($Refresh -or !(Test-Path $stamp) -or (Get-Content $stamp) -ne $hash) {
    python -m pip install --upgrade --target $deps -r requirements.lock
    if ($LASTEXITCODE) { throw "Python setup failed" }
    Set-Content $stamp $hash
}
$env:PYTHONPATH = $deps
if ($Refresh -or !(Test-Path "frontend/node_modules/.bin/vite.cmd")) {
    npm.cmd --prefix frontend ci --ignore-scripts --no-audit --no-fund
    if ($LASTEXITCODE) { throw "Frontend setup failed" }
}
npm.cmd --prefix frontend run build
if ($LASTEXITCODE) { throw "Frontend build failed" }
$env:LANGSMITH_TRACING = "false"
$env:LANGCHAIN_TRACING_V2 = "false"
python -m uvicorn backend.app.workflow.server:app --host 127.0.0.1 --port $Port
