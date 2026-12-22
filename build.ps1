$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
}

& ".venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-build.txt
& ".venv\Scripts\python.exe" -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onedir `
    --name "WatchedAnimeManager" `
    --add-data "watched_anime\schema.sql;watched_anime" `
    "main.py"

Write-Host ""
Write-Host "Build complete: dist\WatchedAnimeManager\WatchedAnimeManager.exe"
