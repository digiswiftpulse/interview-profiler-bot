"""
One-time helper to authorize Google Calendar API (read-only) and save secrets/google_token.json.

Prerequisites:
1. Go to Google Cloud Console -> APIs & Services -> Credentials.
2. Enable "Google Calendar API".
3. Create an OAuth 2.0 Client ID (Desktop App) and download the JSON as:
   secrets/google_credentials.json
4. Run: python scripts/auth_calendar.py
"""

from pathlib import Path
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]
CREDS_FILE = Path("secrets/google_credentials.json")
TOKEN_FILE = Path("secrets/google_token.json")


def main() -> None:
    if not CREDS_FILE.exists():
        raise SystemExit(
            f"Missing {CREDS_FILE}. Download your OAuth Desktop Client JSON from Google Cloud Console first."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(CREDS_FILE), SCOPES)
    creds = flow.run_local_server(port=0)

    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    print(f"Success! Saved Google Calendar OAuth token to {TOKEN_FILE}")


if __name__ == "__main__":
    main()
