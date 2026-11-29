; Installateur Windows de Clone Téléphone (Inno Setup 6).
; Fabriqué automatiquement par .github/workflows/clone-telephone-windows.yml

#define Version GetEnv("CLONE_VERSION")
#if Version == ""
  #define Version "1.0.0"
#endif

[Setup]
AppId={{8C5B2E4A-4D0B-4E7C-9A51-6F2D3B7C1E90}
AppName=Clone Téléphone
AppVersion={#Version}
AppVerName=Clone Téléphone {#Version}
AppPublisher=Clone Téléphone
DefaultDirName={localappdata}\Programs\CloneTelephone
DefaultGroupName=Clone Téléphone
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=sortie
OutputBaseFilename=CloneTelephone-Installation-{#Version}
SetupIconFile=icone.ico
UninstallDisplayIcon={app}\CloneTelephone.exe
UninstallDisplayName=Clone Téléphone
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\CloneTelephone\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Clone Téléphone"; Filename: "{app}\CloneTelephone.exe"
Name: "{autodesktop}\Clone Téléphone"; Filename: "{app}\CloneTelephone.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\CloneTelephone.exe"; Description: "{cm:LaunchProgram,Clone Téléphone}"; Flags: nowait postinstall skipifsilent
