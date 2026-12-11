============================================================
AI INTERVIEW PROFILER — macOS INSTALLATION & USER GUIDE
============================================================

Everything you need (Python, AI libraries, and the meeting
browser) is already bundled inside the installer. You do NOT
need to install Python, Terminal tools, Docker, or any extra
software.

------------------------------------------------------------
1. HOW TO INSTALL & RUN (1-CLICK INSTALL)
------------------------------------------------------------
1. Double-click:
       AI-Interview-Profiler-macOS.dmg

2. Drag "AI-Interview-Profiler" into the "Applications"
   folder inside the window that opens.

3. Open Applications and launch "AI-Interview-Profiler".
   * First launch only: If macOS says the app is from an
     unidentified developer, Right-click (or Control-click)
     "AI-Interview-Profiler" -> click "Open" -> click "Open".

4. The AI Interview Profiler desktop window will open
   automatically (you can also view it in any browser at
   http://127.0.0.1:8765 while the app is running).

------------------------------------------------------------
2. FIRST-TIME SETUP (INSIDE THE APP)
------------------------------------------------------------
Open the "Settings & Connections" tab inside the app:

A) AI Engine (Required)
   - Paste your Google Gemini API Key (from aistudio.google.com).
   - Choose your preferred Urdu Transcript Style:
       * Roman Urdu + English (Recommended)
       * Native Urdu Script
       * Translated to English

B) Email Delivery (Required for emailing reports)
   - SMTP Host: smtp.gmail.com (for Gmail)
   - SMTP Port: 587
   - SMTP Username: your Gmail address
   - SMTP Password: your 16-character Gmail App Password
     (Create one at: myaccount.google.com/apppasswords)
   - Default Report Recipients: comma-separated emails
     (e.g., hr@company.com, manager@company.com)
   - Click "Save All Settings" and then "Send Test Email" to
     confirm reports arrive in your inbox.

C) Automatic Google Calendar Sync (Recommended)
   - Upload your Google OAuth "google_credentials.json" file.
   - Click "Connect Google Calendar" and sign in via browser.
   - Any calendar invite with a Google Meet link and a trigger
     word (e.g. "Interview", "Screening") will automatically
     be joined by the bot 1 minute before start time!
   - Optional: If your company's Google Workspace blocks guest
     participants, click "Open Google Meet Sign-In Window"
     once to sign into a dedicated bot Google account.

------------------------------------------------------------
3. HOW TO USE DAILY
------------------------------------------------------------
- Add your Job Descriptions under the "Job Descriptions (JDs)"
  tab (for example: backend_engineer).
- When scheduling an interview on Google Calendar, add this
  to the invite description (optional, for exact matching):
      [JD: backend_engineer]
      [Candidate: Ali Khan]
      [Notify: interviewer@company.com]
- Keep the app open on your Mac before scheduled interviews.
- After each interview finishes, the app automatically:
    1) Transcribes the Urdu/English conversation
    2) Evaluates candidate strengths & JD Fit Score (0-100%)
    3) Emails the full HTML scorecard + transcript to your team!

All your settings, JDs, and reports are safely saved in:
    ~/.interview-profiler-bot/
