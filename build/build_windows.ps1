# Build 100% self-contained Windows desktop app + hands-off Setup .exe installer
# Includes: Python runtime, all packages, Playwright driver, Chromium browser, WebView2 bindings, SSL certs.
# Run from the project root in PowerShell:
#   .\build\build_windows.ps1

$ErrorActionPreference = "Stop"

Write-Host "1/5 Creating clean build virtual environment..." -ForegroundColor Cyan
if (-not (Test-Path ".venv-build")) {
    python -m venv .venv-build
}
$PY = "$PWD\.venv-build\Scripts\python.exe"

Write-Host "2/5 Installing dependencies + PyInstaller..." -ForegroundColor Cyan
& $PY -m pip install --upgrade pip
& $PY -m pip install -r requirements.txt pyinstaller

Write-Host "3/5 Bundling full Playwright Chromium browser (offline self-contained)..." -ForegroundColor Cyan
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD\playwright-browsers"
& $PY -m playwright install chromium

Write-Host "4/5 Packaging standalone Windows Desktop App with PyInstaller..." -ForegroundColor Cyan
& $PY -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --name "AI-Interview-Profiler" `
    --add-data "app/templates;app/templates" `
    --add-data "jds;jds" `
    --add-data "playwright-browsers;playwright-browsers" `
    --collect-all "playwright" `
    --collect-all "webview" `
    --collect-all "pythonnet" `
    --collect-all "clr_loader" `
    --collect-all "certifi" `
    --collect-all "tzdata" `
    --collect-all "googleapiclient" `
    --collect-all "google_auth_oauthlib" `
    --collect-all "google.genai" `
    --collect-all "pypdf" `
    --collect-all "docx" `
    --collect-all "pystray" `
    --collect-all "PIL" `
    --collect-data "mcp" `
    --hidden-import "app.mcp_server" `
    --hidden-import "mcp.server.mcpserver" `
    --hidden-import "mcp.server.stdio" `
    --hidden-import "mcp.types" `
    --hidden-import "uvicorn.logging" `
    --hidden-import "uvicorn.loops" `
    --hidden-import "uvicorn.loops.auto" `
    --hidden-import "uvicorn.protocols" `
    --hidden-import "uvicorn.protocols.http" `
    --hidden-import "uvicorn.protocols.http.auto" `
    --hidden-import "uvicorn.lifespan" `
    --hidden-import "uvicorn.lifespan.on" `
    desktop.py

Write-Host "5/5 Building single-file Windows Setup Installer (Inno Setup)..." -ForegroundColor Cyan
$isccCandidates = @(
    "iscc",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
)
$isccPath = $null
foreach ($candidate in $isccCandidates) {
    if (Get-Command $candidate -ErrorAction SilentlyContinue) {
        $isccPath = $candidate
        break
    }
    if (Test-Path $candidate) {
        $isccPath = $candidate
        break
    }
}

if ($isccPath) {
    & $isccPath "build\installer_windows.iss"
    Write-Host "`nDone! Share 'dist\installer\AI-Interview-Profiler-Setup-Windows.exe' with your Windows client (zero extra installs required)." -ForegroundColor Green
} else {
    Write-Host "`nApp built at 'dist\AI-Interview-Profiler\AI-Interview-Profiler.exe'." -ForegroundColor Green
    Write-Host "Tip: Install Inno Setup 6 (https://jrsoftware.org/isinfo.php) or run the GitHub Actions workflow to wrap it into a single-file Setup .exe." -ForegroundColor Yellow
}
