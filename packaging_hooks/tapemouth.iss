; Inno Setup script for Tapemouth DAW (Windows Beta installer)
; Build after running build.ps1:
;   iscc packaging_hooks\tapemouth.iss

#define MyAppName "Tapemouth"
#define MyAppVersion "2.4.0-beta.1"
#define MyAppPublisher "Tapemouth"
#define MyAppURL "https://github.com/cs121/tapemouth"
#define MyAppExeName "Tapemouth.exe"

[Setup]
AppId={{8C2C7A72-5E1B-4C44-9E71-0A3B5E9C4F21}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=Tapemouth-Setup-{#MyAppVersion}
SetupIconFile=..\gui\assets\tapemouth.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "fileassoc"; Description: "Associate .afproj and .afpack project files with {#MyAppName}"; GroupDescription: "File associations:"

[Files]
Source: "..\dist\Tapemouth\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; Per-user file associations matching services/desktop_integration.py
Root: HKCU; Subkey: "Software\Classes\.afproj"; ValueType: string; ValueName: ""; ValueData: "Tapemouth.afproj"; Flags: uninsdeletevalue; Tasks: fileassoc
Root: HKCU; Subkey: "Software\Classes\.afproj\OpenWithProgids"; ValueType: string; ValueName: "Tapemouth.afproj"; ValueData: ""; Flags: uninsdeletevalue; Tasks: fileassoc
Root: HKCU; Subkey: "Software\Classes\Tapemouth.afproj"; ValueType: string; ValueName: ""; ValueData: "Tapemouth Project"; Flags: uninsdeletekey; Tasks: fileassoc
Root: HKCU; Subkey: "Software\Classes\Tapemouth.afproj\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"",0"; Tasks: fileassoc
Root: HKCU; Subkey: "Software\Classes\Tapemouth.afproj\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: fileassoc

Root: HKCU; Subkey: "Software\Classes\.afpack"; ValueType: string; ValueName: ""; ValueData: "Tapemouth.afpack"; Flags: uninsdeletevalue; Tasks: fileassoc
Root: HKCU; Subkey: "Software\Classes\.afpack\OpenWithProgids"; ValueType: string; ValueName: "Tapemouth.afpack"; ValueData: ""; Flags: uninsdeletevalue; Tasks: fileassoc
Root: HKCU; Subkey: "Software\Classes\Tapemouth.afpack"; ValueType: string; ValueName: ""; ValueData: "Tapemouth Project with Audio"; Flags: uninsdeletekey; Tasks: fileassoc
Root: HKCU; Subkey: "Software\Classes\Tapemouth.afpack\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"",0"; Tasks: fileassoc
Root: HKCU; Subkey: "Software\Classes\Tapemouth.afpack\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: fileassoc

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
