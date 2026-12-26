; GCLauncher installer for Windows (Inno Setup 6 or 7).
; Installs for the current user only, so neither installing nor updating needs admin rights.
; Built by .github/workflows/build.yml:  iscc /DAppVersion=0.8.0 /DSourceExe=... installer\gclauncher.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceExe
  #define SourceExe "..\dist\GCLauncher-windows-x64.exe"
#endif
#ifndef IconFile
  #define IconFile "..\dist\icon.ico"
#endif

[Setup]
AppId={{967D32EB-B4AB-4332-A818-25DDFA324C76}
AppName=GCLauncher
AppVersion={#AppVersion}
AppVerName=GCLauncher {#AppVersion}
AppPublisher=propanisen
AppPublisherURL=https://github.com/propanisen/GCLauncher
AppSupportURL=https://github.com/propanisen/GCLauncher/issues
AppUpdatesURL=https://github.com/propanisen/GCLauncher/releases
DefaultDirName={autopf}\GCLauncher
DefaultGroupName=GCLauncher
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=GCLauncher-Setup-x64
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\GCLauncher.exe
UninstallDisplayName=GCLauncher
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceExe}"; DestDir: "{app}"; DestName: "GCLauncher.exe"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\GCLauncher"; Filename: "{app}\GCLauncher.exe"
Name: "{autodesktop}\GCLauncher"; Filename: "{app}\GCLauncher.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\GCLauncher.exe"; Description: "{cm:LaunchProgram,GCLauncher}"; Flags: nowait postinstall skipifsilent
; After a self-update (silent, started by the launcher) start the new version again.
Filename: "{app}\GCLauncher.exe"; Flags: nowait; Check: IsSelfUpdate

[Code]
function SetEnvironmentVariable(Name, Value: String): Boolean;
  external 'SetEnvironmentVariableW@kernel32.dll stdcall';

{ Launchers up to 0.11.3 start this setup with the variables of their own one-file exe, and the
  new GCLauncher.exe would look for Python in their deleted temporary folder. }
function InitializeSetup: Boolean;
begin
  SetEnvironmentVariable('PYINSTALLER_RESET_ENVIRONMENT', '1');
  Result := True;
end;

function IsSelfUpdate: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:UPDATE|0}') = '1');
end;
