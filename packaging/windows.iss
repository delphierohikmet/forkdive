; Built by packaging/build.py. Installs for the current user, no administrator rights.
[Setup]
AppId={{6B0F2C3E-6C0E-4D0B-9E57-4F6F726B6469}
AppName=Forkdive
AppVersion={#Version}
AppPublisher=zers
AppPublisherURL=https://forkdive.zers.dev
DefaultDirName={localappdata}\Programs\Forkdive
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
OutputBaseFilename=Forkdive-{#Version}-windows-x64
SetupIconFile=..\desktop\assets\Forkdive.ico
UninstallDisplayIcon={app}\ui\forkdive-ui.exe
LicenseFile=..\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Languages]
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
Type: filesandordirs; Name: "{app}\core"
Type: filesandordirs; Name: "{app}\ui"

[Files]
Source: "build\app\forkdive\*"; DestDir: "{app}\core"; Flags: recursesubdirs ignoreversion
Source: "build\ui\*"; DestDir: "{app}\ui"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Forkdive"; Filename: "{app}\ui\forkdive-ui.exe"
Name: "{autodesktop}\Forkdive"; Filename: "{app}\ui\forkdive-ui.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ui\forkdive-ui.exe"; Description: "{cm:LaunchProgram,Forkdive}"; Flags: nowait postinstall skipifsilent

[Code]
procedure StopForkdive;
var Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM forkdive-ui.exe /IM forkdive-core.exe /IM forkdive-engine.exe /IM forkdive-speech.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopForkdive;
  Result := '';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usUninstall then StopForkdive;
  if (Step = usPostUninstall) and DirExists(ExpandConstant('{localappdata}\Forkdive\models')) then
    DelTree(ExpandConstant('{localappdata}\Forkdive\models'), True, True, True);
end;
