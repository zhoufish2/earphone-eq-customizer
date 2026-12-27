# Build Earphone EQ Customizer standalone exe + Windows Setup installer
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "=== 1. Building EarphoneEQCustomizer.exe with PyInstaller ===" -ForegroundColor Cyan
pyinstaller --noconfirm --clean --onefile --windowed `
    --name "EarphoneEQCustomizer" `
    --icon "app_icon.ico" `
    --add-data "app_icon.ico;." `
    --exclude-module PIL --exclude-module numpy --exclude-module scipy `
    --exclude-module matplotlib --exclude-module pandas --exclude-module pytest `
    app.py

$isccCandidates = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
)
$iscc = $isccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1

if ($iscc -and (Test-Path "redist\EqualizerAPO-x64-1.4.2.exe")) {
    Write-Host "=== 2. Building Windows Setup Installer with Inno Setup ===" -ForegroundColor Cyan
    & $iscc "installer\setup.iss"
    Write-Host "Done! Check release\EarphoneEQCustomizer-Setup-v1.0.0.exe" -ForegroundColor Green
} else {
    Write-Warning "Skipping Setup installer build (ISCC or redist\EqualizerAPO-x64-1.4.2.exe missing)."
}
