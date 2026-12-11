# AI Interview Profiler — Self-Hosted Desktop App (Windows & macOS)

A standalone, self-hosted desktop application that:
1. **Automatically syncs with Google Calendar** and joins scheduled Google Meet interviews.
2. **Captures meeting audio natively on Windows & macOS** directly inside Chromium (no Docker, no PulseAudio, no BlackHole/VB-Cable drivers, and silent on the client's speakers).
3. **Transcribes Urdu + English code-switched interviews** with speaker labels (`Interviewer` vs. `Candidate`) via Google Gemini.
4. **Profiles each candidate against your Job Description (JD)** — strengths with evidence quotes, gaps, requirement-by-requirement matrix, overall JD fit score (0–100%), and hiring recommendation.
5. **Emails the executive HTML report** (plus attached transcript & JSON scorecard) automatically to the hiring team.

---

## Quick Start (Developer / Local Run)

```powershell
# 1. Create virtual environment & install dependencies
python -m venv .venv
.\.venv\Scripts\Activate.ps1      # On macOS: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

# 2. Launch the Desktop App
python desktop.py
```

---

## Building Hands-Off Installers to Share with Your Client

Both installers are **100% self-contained** — they bundle the Python runtime, all Python packages, Playwright driver, full Chromium browser, WebView bindings, and SSL root certificates. Your client does **not** need to install Python, Docker, Playwright, or audio drivers.

### Windows (`AI-Interview-Profiler-Setup-Windows.exe`)
Run from PowerShell on Windows:
```powershell
.\build\build_windows.ps1
```
- Creates a single-file installer at `dist\installer\AI-Interview-Profiler-Setup-Windows.exe` (via Inno Setup 6, no admin privileges required, adds Start Menu + Desktop shortcuts).

### macOS (`AI-Interview-Profiler-macOS.dmg`)
Run on a Mac:
```bash
chmod +x build/build_mac.sh
./build/build_mac.sh
```
- Creates a drag-to-Applications disk image at `dist/AI-Interview-Profiler-macOS.dmg`.

### Automated Both-Platform Build (GitHub Actions)
Push this repo to GitHub and trigger the **Build Self-Contained Windows & macOS Installers** workflow under the **Actions** tab (`.github/workflows/build-installers.yml`) to download both ready-to-share installers:
- `AI-Interview-Profiler-Setup-Windows.exe` (Windows)
- `AI-Interview-Profiler-macOS.dmg` (macOS)

---

## Client Setup Guide (All Done Inside the App UI — No Coding Needed)

1. **Open the App** (`AI-Interview-Profiler`).
2. Go to **Settings & Connections**:
   - Paste your **Gemini API Key** (from Google AI Studio) and pick your preferred **Urdu Transcript Style** (Roman Urdu, Native Urdu Script, or English Translated).
   - Enter your **Email (SMTP)** details (e.g., `smtp.gmail.com`, Port `587`, Gmail address + 16-character **Gmail App Password**) and default **Recipient Emails**.
   - Click **Save All Settings** → **Send Test Email** to verify inbox delivery.
3. **Connect Google Calendar (for Automatic Joining)**:
   - Upload `google_credentials.json` (OAuth Desktop Client JSON from Google Cloud Console with Calendar API enabled).
   - Click **Connect Google Calendar** and approve in the browser popup.
   - *(Optional)* If your Google Workspace blocks guests from joining Meet calls, click **Open Google Meet Sign-In Window** once to sign into a dedicated bot Google account.
4. **Add Job Descriptions (JDs)**:
   - Go to the **Job Descriptions (JDs)** tab and paste each role's JD (e.g., `backend_engineer`).
5. **Schedule Interviews on Google Calendar**:
   - Include a trigger word like `Interview` in the event title and attach a Google Meet link.
   - Optionally tag the JD and candidate in the calendar invite description:
     ```
     [JD: backend_engineer]
     [Candidate: Ali Khan]
     [Notify: hiring-lead@company.com]
     ```
   - The app automatically joins 1 minute before the call, records silently, leaves when the call ends, profiles the Urdu interview against the JD, and emails the scorecard!

---

## Connect to Claude Desktop / Claude Code (MCP)

AI Interview Profiler includes a built-in **MCP Server** (`--mcp` mode) exposing 7 tools to Claude:
- `list_interviews`, `get_candidate_profile`, `get_interview_transcript`
- `compare_candidates`, `search_transcripts`
- `list_job_descriptions`, `save_job_description`

**Setup (1 click):**
1. Open the desktop app → **Settings & Connections** tab.
2. Click **1-Click Connect Claude Desktop** (automatically writes `interview-profiler` into `claude_desktop_config.json` on Windows or macOS), then restart Claude Desktop.
3. For **Claude Code** or other MCP clients, click **Copy MCP JSON** from the same card.
