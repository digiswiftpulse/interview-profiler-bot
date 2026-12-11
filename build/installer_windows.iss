; Inno Setup Script — Single-File Hands-Off Windows Installer
; Bundles Python runtime, all packages, WebView2/pythonnet, Playwright driver, and Chromium.
; Client simply double-clicks AI-Interview-Profiler-Setup-Windows.exe (no admin rights needed).

#define MyAppName "AI Interview Profiler"
#define MyAppVersion "1.2.0"
#define MyAppPublisher "AI Interview Profiler"
#define MyAppExeName "AI-Interview-Profiler.exe"

[Setup]
AppId={{8E9A7D1C-4C12-4F55-9B3E-2A7F8D6C1E44}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\AI-Interview-Profiler
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
OutputDir=..\dist\installer
OutputBaseFilename=AI-Interview-Profiler-Setup-Windows
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\AI-Interview-Profiler\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
