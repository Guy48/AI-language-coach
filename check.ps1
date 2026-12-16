# Runs every lint, type and test check for both apps. Stops at the first failure.
$ErrorActionPreference = 'Stop'

function Invoke-Check([string]$Folder, [string]$Command) {
    Write-Host "`n[$Folder] $Command" -ForegroundColor Cyan
    Push-Location (Join-Path $PSScriptRoot $Folder)
    try {
        Invoke-Expression $Command
        if ($LASTEXITCODE -ne 0) { throw "Check failed: [$Folder] $Command" }
    }
    finally { Pop-Location }
}

Invoke-Check backend 'uv run ruff format --check .'
Invoke-Check backend 'uv run ruff check .'
Invoke-Check backend 'uv run pyright'
Invoke-Check backend 'uv run pytest'
Invoke-Check frontend 'npm run lint'
Invoke-Check frontend 'npm run typecheck'
Invoke-Check frontend 'npm test'
Invoke-Check frontend 'npm run e2e'  # builds first

Write-Host "`nAll checks passed." -ForegroundColor Green
