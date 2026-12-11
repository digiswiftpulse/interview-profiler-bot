"""
Native Desktop Application Launcher for Windows & macOS.

- Starts the local FastAPI + Google Calendar Auto-Join engine in a background thread.
- Opens a native desktop window via pywebview.
- On Windows, minimizes to the System Tray when closed so scheduled Google Meet
  interviews continue to be joined automatically in the background.
"""

import os
import platform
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


def _create_tray_icon_image():
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (15, 23, 42, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((8, 8, 56, 56), fill=(37, 99, 235, 255))
    draw.ellipse((22, 22, 42, 42), fill=(255, 255, 255, 255))
    return img


def main() -> None:
    if "--mcp" in sys.argv:
        from app.mcp_server import run_mcp_server

        run_mcp_server()
        return

    settings.ensure_directories()

    server_thread = threading.Thread(target=_start_server, daemon=True)
    server_thread.start()

    url = f"http://{settings.host}:{settings.port}"
    time.sleep(1.5)

    try:
        import webview  # type: ignore

        quitting = {"flag": False}
        window = webview.create_window(
            title="AI Interview Profiler",
            url=url,
            width=1260,
            height=840,
            min_size=(960, 640),
        )

        # System Tray background mode on Windows (macOS keeps Cocoa loop exclusively for pywebview)
        if platform.system().lower() == "windows":
            try:
                import pystray

                def on_open(icon, item):
                    window.show()
                    try:
                        window.restore()
                    except Exception:
                        pass

                def on_open_browser(icon, item):
                    webbrowser.open(url)

                def on_quit(icon, item):
                    quitting["flag"] = True
                    icon.stop()
                    window.destroy()

                tray = pystray.Icon(
                    "AI Interview Profiler",
                    _create_tray_icon_image(),
                    "AI Interview Profiler (Running)",
                    menu=pystray.Menu(
                        pystray.MenuItem("Open Dashboard", on_open, default=True),
                        pystray.MenuItem("Open in Browser", on_open_browser),
                        pystray.MenuItem("Quit", on_quit),
                    ),
                )

                def on_closing():
                    if quitting["flag"]:
                        return True
                    window.hide()
                    return False

                window.events.closing += on_closing
                threading.Thread(target=tray.run, daemon=True).start()
            except Exception:
                pass

        webview.start()
    except ImportError:
        webbrowser.open(url)
        print(f"AI Interview Profiler running at {url}. Press Ctrl+C to exit.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
