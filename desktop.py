"""
Native Desktop Application Launcher for Windows & macOS.

Starts the local FastAPI + Google Calendar Auto-Join engine in a background thread
and opens a native desktop window (via pywebview) — falling back to the system browser
if pywebview is not installed.
"""

import os
import shutil
import sys
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn


def _configure_bundled_runtime() -> None:
    """
    Configure bundled Playwright Chromium, SSL root certificates, and seed
    sample JDs when running as a packaged Windows/macOS desktop app.
    """
    try:
        import certifi

        ca_bundle = certifi.where()
        os.environ.setdefault("SSL_CERT_FILE", ca_bundle)
        os.environ.setdefault("REQUESTS_CA_BUNDLE", ca_bundle)
    except Exception:
        pass

    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass = Path(getattr(sys, "_MEIPASS"))
        mac_resources_browsers = (
            Path(sys.executable).resolve().parent.parent / "Resources" / "playwright-browsers"
        )
        for candidate in (mac_resources_browsers, meipass / "playwright-browsers"):
            if candidate.exists():
                os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(candidate)
                break

        # Seed sample JDs into user's writable data folder on first run
        bundled_jds = meipass / "jds"
        user_jds = Path.home() / ".interview-profiler-bot" / "jds"
        if bundled_jds.exists() and not user_jds.exists():
            shutil.copytree(bundled_jds, user_jds)


_configure_bundled_runtime()

from app.config import settings
from app.main import app


def _start_server() -> None:
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level="info",
    )


def main() -> None:
    settings.ensure_directories()

    server_thread = threading.Thread(target=_start_server, daemon=True)
    server_thread.start()

    url = f"http://{settings.host}:{settings.port}"
    time.sleep(1.5)

    try:
        import webview  # type: ignore

        webview.create_window(
            title="AI Interview Profiler",
            url=url,
            width=1220,
            height=820,
            min_size=(960, 640),
        )
        webview.start()
    except ImportError:
        # Fallback if pywebview isn't installed in dev mode
        webbrowser.open(url)
        print(f"AI Interview Profiler running at {url}. Press Ctrl+C to exit.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
