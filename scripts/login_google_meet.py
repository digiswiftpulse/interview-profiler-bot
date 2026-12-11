"""
Optional one-time helper to log into a dedicated Google account for the Meet Bot.
Use this ONLY if your Google Workspace blocks unauthenticated guests from joining Meet links.

Run: python scripts/login_google_meet.py
A browser window will open. Sign into your dedicated bot Google account, then press Enter in the terminal.
"""

import asyncio
from pathlib import Path
from playwright.async_api import async_playwright

STATE_FILE = Path("secrets/meet_auth_state.json")


async def main() -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()
        await page.goto("https://accounts.google.com/")
        print("\n>>> Sign into the bot's Google account in the opened browser window.")
        input(">>> Once signed in (you can also visit meet.google.com to verify), press ENTER here...")
        await context.storage_state(path=str(STATE_FILE))
        await browser.close()
        print(f"Saved authenticated browser session to {STATE_FILE}")


if __name__ == "__main__":
    asyncio.run(main())
