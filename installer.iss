; Inno Setup — بيبني Pulse-Setup.exe على ويندوز (بيتشغّل من GitHub Actions)
; الملفات بتيجي من مجلد dist\pulse اللي الـ workflow بيجهّزه.

#define AppName "Pulse"
#define AppVersion "__VERSION__"

[Setup]
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Pulse
DefaultDirName={localappdata}\Pulse\app
DefaultGroupName=Pulse
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=Pulse-Setup
SetupIconFile=dist\pulse\pulse.ico
UninstallDisplayIcon={app}\pulse.ico
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Shortcut on the desktop"; GroupDescription: "Shortcuts:"

[Files]
Source: "dist\pulse\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\Pulse"; Filename: "{app}\run-windows.bat"; IconFilename: "{app}\pulse.ico"; WorkingDir: "{app}"
Name: "{autodesktop}\Pulse"; Filename: "{app}\run-windows.bat"; IconFilename: "{app}\pulse.ico"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\run-windows.bat"; Description: "Start Pulse"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; بيانات المستخدم في %APPDATA%\Pulse ومش بنلمسها. سيبها، عشان التحديث ما يمسحهاش.
Type: filesandordirs; Name: "{app}"
