============================================================
AI INTERVIEW PROFILER — WINDOWS INSTALLATION & USER GUIDE
============================================================

Everything you need (Python, AI libraries, and the meeting
browser) is already bundled inside this folder. You do NOT
need to install Python, Docker, or any extra software.

------------------------------------------------------------
1. HOW TO INSTALL & RUN
------------------------------------------------------------
1. Extract (Unzip) this entire ZIP file to a permanent folder
   on your PC (for example: C:\Users\YourName\AI-Interview-Profiler).
   IMPORTANT: Do NOT run the .exe directly from inside the ZIP.

2. Open the extracted folder and double-click:
       AI-Interview-Profiler.exe

3. If Windows SmartScreen shows "Windows protected your PC":
   Click "More info" -> "Run anyway".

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
- Leave the app open on your PC before scheduled interviews.
- After each interview finishes, the app automatically:
    1) Transcribes the Urdu/English conversation
    2) Evaluates candidate strengths & JD Fit Score (0-100%)
    3) Emails the full HTML scorecard + transcript to your team!

- You can also test immediately anytime via the "Upload
  Recorded Urdu Interview" box on the main screen.

All your settings, JDs, and reports are safely saved in:
    C:\Users\<YourUsername>\.interview-profiler-bot\
