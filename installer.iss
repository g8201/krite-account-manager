#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{BAE3F8C0-84D4-45A3-9027-2D0175B8E5B8}
AppName=Krite Account Manager
AppVersion={#AppVersion}
AppPublisher=Krite Account Manager
DefaultDirName={localappdata}\Programs\Krite Account Manager
DefaultGroupName=Krite Account Manager
UninstallDisplayIcon={app}\krite-account-manager.exe
SetupIconFile=assets\krite.ico
OutputDir=installer-out
OutputBaseFilename=krite-account-manager-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\krite-account-manager.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\krite-account-manager-en.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Krite Account Manager"; Filename: "{app}\krite-account-manager.exe"; Languages: russian
Name: "{autoprograms}\Krite Account Manager"; Filename: "{app}\krite-account-manager-en.exe"; Languages: english
Name: "{autodesktop}\Krite Account Manager"; Filename: "{app}\krite-account-manager.exe"; Tasks: desktopicon; Languages: russian
Name: "{autodesktop}\Krite Account Manager"; Filename: "{app}\krite-account-manager-en.exe"; Tasks: desktopicon; Languages: english

[Run]
Filename: "{app}\krite-account-manager.exe"; Description: "{cm:LaunchProgram,Krite Account Manager}"; Flags: nowait postinstall skipifsilent; Languages: russian
Filename: "{app}\krite-account-manager-en.exe"; Description: "{cm:LaunchProgram,Krite Account Manager}"; Flags: nowait postinstall skipifsilent; Languages: english
Filename: "{app}\krite-account-manager.exe"; Flags: nowait skipifnotsilent; Languages: russian; Check: IsKriteUpdate
Filename: "{app}\krite-account-manager-en.exe"; Flags: nowait skipifnotsilent; Languages: english; Check: IsKriteUpdate

[CustomMessages]
russian.KriteLocked=Не удалось обновить Krite. Закройте все окна Krite и повторите обновление. Если ошибка повторится, проверьте доступ к папке установки.
english.KriteLocked=Krite could not update. Close all Krite windows and try again. If this persists, check access to the installation folder.

[Code]
function SetEnvironmentVariable(Name, Value: String): Integer;
  external 'SetEnvironmentVariableW@kernel32.dll stdcall';

function InitializeSetup(): Boolean;
begin
  Result := SetEnvironmentVariable('PYINSTALLER_RESET_ENVIRONMENT', '1') <> 0;
end;

function IsKriteUpdate(): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if Uppercase(ParamStr(I)) = '/KRITEUPDATE' then
      Result := True;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := ((PageID = wpSelectTasks) or (PageID = wpReady)) and
    FileExists(ExpandConstant('{app}\krite-account-manager.exe'));
end;

function OpenExistingFile(Name: String; Access, Share, Security, Disposition, Flags, Template: LongWord): Integer;
  external 'CreateFileW@kernel32.dll stdcall';
function ReleaseFile(Handle: Integer): Integer;
  external 'CloseHandle@kernel32.dll stdcall';

function ReadyForUpdate(const Path: String): Boolean;
var
  Handle: Integer;
begin
  Result := True;
  if not FileExists(Path) then Exit;
  { GENERIC_WRITE, exclusive, OPEN_EXISTING. Never truncate or modify the file. }
  Handle := OpenExistingFile(Path, $40000000, 0, 0, 3, 0, 0);
  Result := Handle <> -1;
  if Result then ReleaseFile(Handle);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Attempt: Integer;
  RussianExe, EnglishExe: String;
begin
  Result := '';
  if not IsKriteUpdate then Exit;
  RussianExe := ExpandConstant('{app}\krite-account-manager.exe');
  EnglishExe := ExpandConstant('{app}\krite-account-manager-en.exe');
  { The PyInstaller parent may outlive the GUI. Wait before Restart Manager runs. }
  for Attempt := 0 to 150 do
  begin
    if ReadyForUpdate(RussianExe) and ReadyForUpdate(EnglishExe) then
    begin
      Log('Krite executables ready for update');
      Exit;
    end;
    if Attempt = 0 then Log('Waiting for Krite executables to be released');
    if Attempt < 150 then Sleep(200);
  end;
  Result := CustomMessage('KriteLocked');
end;
