$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repoRoot 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw 'Run the README backend setup first.' }
Start-Process -FilePath $python -ArgumentList '-m','uvicorn','app.main:app','--reload','--port','8000' -WorkingDirectory (Join-Path $repoRoot 'backend') -WindowStyle Hidden
Start-Process -FilePath 'npm' -ArgumentList 'run','dev','--','--host','127.0.0.1' -WorkingDirectory (Join-Path $repoRoot 'frontend') -WindowStyle Hidden
Write-Host 'Frontend: http://127.0.0.1:5173'
Write-Host 'API docs: http://127.0.0.1:8000/docs'
