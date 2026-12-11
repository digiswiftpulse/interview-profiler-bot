#!/usr/bin/env bash
# Build 100% self-contained macOS desktop app + drag-to-Applications .dmg installer
# Includes: Python runtime, all packages, Playwright driver, Chromium browser, WebKit/pywebview, SSL certs.
# Run on macOS from the project root:
#   chmod +x build/build_mac.sh && ./build/build_mac.sh

set -euo pipefail

echo "1/5 Creating clean build virtual environment..."
python3 -m venv .venv-build
PY="$PWD/.venv-build/bin/python"

echo "2/5 Installing dependencies + PyInstaller..."
"$PY" -m pip install --upgrade pip
"$PY" -m pip install -r requirements.txt pyinstaller

echo "3/5 Bundling full Playwright Chromium browser (offline self-contained)..."
export PLAYWRIGHT_BROWSERS_PATH="$PWD/playwright-browsers"
"$PY" -m playwright install chromium

echo "4/5 Packaging standalone macOS .app bundle with PyInstaller..."
"$PY" -m PyInstaller \
  --noconfirm \
  --clean \
  --windowed \
  --name "AI-Interview-Profiler" \
  --osx-bundle-identifier "com.interviewprofiler.desktop" \
  --add-data "app/templates:app/templates" \
  --add-data "jds:jds" \
  --collect-all "playwright" \
  --collect-all "webview" \
  --collect-all "certifi" \
  --collect-all "tzdata" \
  --collect-all "googleapiclient" \
  --collect-all "google_auth_oauthlib" \
  --collect-all "google.genai" \
  --collect-all "pypdf" \
  --collect-all "docx" \
  --collect-all "PIL" \
  --collect-data "mcp" \
  --hidden-import "app.mcp_server" \
  --hidden-import "mcp.server.mcpserver" \
  --hidden-import "mcp.server.stdio" \
  --hidden-import "mcp.types" \
  --hidden-import "uvicorn.logging" \
  --hidden-import "uvicorn.loops" \
  --hidden-import "uvicorn.loops.auto" \
  --hidden-import "uvicorn.protocols" \
  --hidden-import "uvicorn.protocols.http" \
  --hidden-import "uvicorn.protocols.http.auto" \
  --hidden-import "uvicorn.lifespan" \
  --hidden-import "uvicorn.lifespan.on" \
  desktop.py

echo "Copying Playwright Chromium bundle into macOS .app Resources (preserving Chrome.app signatures)..."
mkdir -p "dist/AI-Interview-Profiler.app/Contents/Resources"
cp -R "playwright-browsers" "dist/AI-Interview-Profiler.app/Contents/Resources/playwright-browsers"

echo "5/5 Creating drag-to-Applications macOS DMG installer..."
DMG_STAGING="dist/dmg_staging"
rm -rf "$DMG_STAGING" "dist/AI-Interview-Profiler-macOS.dmg"
mkdir -p "$DMG_STAGING"
cp -R "dist/AI-Interview-Profiler.app" "$DMG_STAGING/"
ln -s /Applications "$DMG_STAGING/Applications"

if command -v hdiutil >/dev/null 2>&1; then
  hdiutil create -volname "AI Interview Profiler" \
    -srcfolder "$DMG_STAGING" \
    -ov -format UDZO \
    "dist/AI-Interview-Profiler-macOS.dmg"
  rm -rf "$DMG_STAGING"

  mkdir -p releases/mac_pkg
  rm -rf releases/mac_pkg/*
  cp "dist/AI-Interview-Profiler-macOS.dmg" releases/mac_pkg/
  cp "build/README_MACOS.txt" releases/mac_pkg/
  (cd releases/mac_pkg && zip -r "../AI-Interview-Profiler-macOS.zip" .)
  rm -rf releases/mac_pkg
  echo "Done! Share releases/AI-Interview-Profiler-macOS.zip (contains 1-click .dmg + README_MACOS.txt)."
else
  echo "Done! Share dist/AI-Interview-Profiler.app with your Mac client."
fi
