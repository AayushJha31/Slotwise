<#
.SYNOPSIS
    One-command helper for local SlotWise development on Windows.

.EXAMPLE
    .\dev.ps1 up       # Postgres + Redis in Docker; API, worker and Beat in their own windows
    .\dev.ps1 down     # stop all of it
    .\dev.ps1 test     # pytest with coverage
    .\dev.ps1 check    # the full quality gate (lint, django check, migrations check, tests)
    .\dev.ps1 shell    # Django shell
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet("up", "down", "test", "check", "shell")]
    [string]$Command = "up"
)

Set-Location $PSScriptRoot
$pidFile  = Join-Path $PSScriptRoot ".dev-pids"
$activate = Join-Path $PSScriptRoot "venv\Scripts\Activate.ps1"

function Start-Window([string]$title, [string]$cmd) {
    $inner = "`$Host.UI.RawUI.WindowTitle = '$title'; & '$activate'; $cmd"
    $proc = Start-Process powershell -ArgumentList "-NoExit", "-Command", $inner `
        -WorkingDirectory $PSScriptRoot -PassThru
    return $proc.Id
}

function Step([string]$label, [scriptblock]$block) {
    Write-Host "==> $label" -ForegroundColor Cyan
    & $block
    if ($LASTEXITCODE -ne 0) {
        Write-Host "FAILED: $label" -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

switch ($Command) {
    "up" {
        if (Test-Path $pidFile) {
            Write-Host "Already running. Use '.\dev.ps1 down' first." -ForegroundColor Yellow
            exit 1
        }

        # If the full Docker stack is up, its worker and Beat would duplicate ours.
        docker compose stop web worker beat 2>&1 | Out-Null

        Step "Starting Postgres and Redis" { docker compose up -d --wait db redis }

        $ids = @()
        $ids += Start-Window "SlotWise API"    "python manage.py runserver"
        $ids += Start-Window "SlotWise Worker" "celery -A config worker -l info --pool=solo"
        $ids += Start-Window "SlotWise Beat"   "celery -A config beat -l info"
        $ids | Set-Content $pidFile

        Write-Host ""
        Write-Host "Running:" -ForegroundColor Green
        Write-Host "  API    http://localhost:8000"
        Write-Host "  Docs   http://localhost:8000/api/docs/"
        Write-Host "  Admin  http://localhost:8000/admin/"
        Write-Host "Stop everything with: .\dev.ps1 down"
    }

    "down" {
        if (Test-Path $pidFile) {
            foreach ($id in Get-Content $pidFile) {
                taskkill /PID $id /T /F 2>&1 | Out-Null   # /T also kills the child python/celery processes
            }
            Remove-Item $pidFile
        }
        docker compose stop db redis
        Write-Host "Stopped. Your database data is kept." -ForegroundColor Green
    }

    "test" {
        & $activate
        pytest --cov
    }

    "check" {
        & $activate
        Step "ruff"                 { ruff check . }
        Step "django check"         { python manage.py check }
        Step "migrations are in sync" { python manage.py makemigrations --check --dry-run }
        Step "tests and coverage"   { pytest --cov }
        Write-Host "All checks passed." -ForegroundColor Green
    }

    "shell" {
        & $activate
        python manage.py shell
    }
}
