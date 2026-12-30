; Inno Setup script for the Windows installer of SeaV (provisional name).
; Built by scripts/build_windows.ps1, which passes AppVersion, OutputBaseName, SourceDir, OutputDir and IconFile.
; Saved as UTF-8 with BOM so that Inno Setup reads the French messages correctly.

#ifndef AppVersion
  #error AppVersion must be defined: run scripts/build_windows.ps1
#endif
#ifndef OutputBaseName
  #error OutputBaseName must be defined: run scripts/build_windows.ps1
#endif

#define AppName "SeaV"
#define AppExe "SeaV.exe"

[Setup]
; Never change AppId: Windows uses it to recognise updates and the uninstaller.
AppId={{4FE72B6D-DCC5-4334-8BC4-1BF720CD1821}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=AoHane
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\SeaV
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Current user only, never an administrator prompt: nothing is written outside the user profile (no registry run key).
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
LicenseFile=..\LICENSE
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir={#OutputDir}
OutputBaseFilename={#OutputBaseName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
french.RemoveUserData=Supprimer aussi votre dossier de travail SeaV (profil, CV, sauvegardes et PDF) ?%n%n%1%n%nChoisissez « Non » pour le conserver : il est à vous, il ne fait pas partie du programme.
english.RemoveUserData=Also delete your SeaV workspace (profile, CVs, backups and PDFs)?%n%n%1%n%nChoose "No" to keep it: it is yours, it is not part of the program.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Remove the runtime of a previous version so that no outdated library is left behind (never the user's workspace).
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "BlueShrimp.SeaV"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "BlueShrimp.SeaV"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
// Same place as seav.workspace.default_root(): Documents (as Windows shows it, OneDrive redirection included).
// SEAV_HOME, a developer's variable, is deliberately ignored here.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Folder: String;
begin
  if CurUninstallStep <> usPostUninstall then
    Exit;
  // The workspace is kept unless the user explicitly says yes; a silent uninstall (the Launcher's) always keeps it.
  if UninstallSilent then
    Exit;
  Folder := ExpandConstant('{userdocs}\SeaV');
  if not DirExists(Folder) then
    Exit;
  if MsgBox(FmtMessage(CustomMessage('RemoveUserData'), [Folder]), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then
    Exit;
  DelTree(Folder, True, True, True);
end;
