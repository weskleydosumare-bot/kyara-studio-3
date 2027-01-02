#ifndef KyaraVersion
  #define KyaraVersion "3.0.15"
#endif
#define KyaraName "Kyara Studio 3"
#define KyaraExe "Kyara-Studio-3.exe"
#define Repository "https://github.com/weskleydosumare-bot/kyara-studio-3"

[Setup]
AppId={{CBFD7245-2D20-4AF4-8985-DCDAA89EF74B}
AppName={#KyaraName}
AppVersion={#KyaraVersion}
AppPublisher=Kyara Studio
AppPublisherURL={#Repository}
AppSupportURL={#Repository}/issues
AppUpdatesURL={#Repository}/releases
VersionInfoVersion={#KyaraVersion}
VersionInfoProductName={#KyaraName}
DefaultDirName={code:ProfileDirectory}
UsePreviousAppDir=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
MinVersion=10.0
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
CloseApplications=no
RestartApplications=no
UninstallDisplayName={#KyaraName}
UninstallDisplayIcon={app}\Kyara.ico
OutputDir=..\dist
OutputBaseFilename=Kyara-Studio-3-Setup
SetupIconFile=Kyara.ico
WizardStyle=modern
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Files]
Source: "..\{#KyaraExe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\SHA512.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "Kyara.ico"; DestDir: "{app}"; Flags: ignoreversion
#ifdef ReserveOCR
Source: "..\build\tesseract\*"; DestDir: "{app}\motor\tesseract"; Flags: ignoreversion recursesubdirs
#endif

[Icons]
Name: "{userdesktop}\{#KyaraName}"; Filename: "{app}\{#KyaraExe}"; Parameters: "-dir ""{app}"""; WorkingDir: "{app}"; IconFilename: "{app}\Kyara.ico"
Name: "{userprograms}\{#KyaraName}"; Filename: "{app}\{#KyaraExe}"; Parameters: "-dir ""{app}"""; WorkingDir: "{app}"; IconFilename: "{app}\Kyara.ico"

[Run]
Filename: "{app}\{#KyaraExe}"; Parameters: "-dir ""{app}"""; WorkingDir: "{app}"; Description: "Abrir {#KyaraName}"; Flags: nowait postinstall skipifsilent

[Code]
const
  StartupKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  StartupValue = 'KyaraStudio3';
  AppUnavailable = 'Não foi possível acessar o executável da Kyara. Se ela estiver aberta, encerre pelo painel quando a apuração terminar e tente novamente.';

function ProfileDirectory(Param: String): String;
var
  Prepared: String;
  Marker: AnsiString;
begin
  Result := ExpandConstant('{localappdata}\KyaraStudio3');
  if FileExists(Result + '\estudio.json') then
    Exit;
  Prepared := ExpandConstant('{localappdata}\SentinelX\workspace\Kyara-Studio-3');
  if FileExists(Prepared + '\estudio.json') or
     (LoadStringFromFile(Prepared + '\perfil-kyara.txt', Marker) and
      (Trim(String(Marker)) = '{#KyaraName}')) then
    Result := Prepared;
end;

function CanReplaceApplication: Boolean;
var
  Filename: String;
  FileHandle: TFileStream;
begin
  Filename := ExpandConstant('{app}\{#KyaraExe}');
  Result := True;
  if FileExists(Filename) then begin
    try
      FileHandle := TFileStream.Create(Filename, fmOpenWrite or fmShareExclusive);
      FileHandle.Free;
    except
      Log(GetExceptionMessage);
      Result := False;
    end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not CanReplaceApplication then
    Result := AppUnavailable;
end;

function InitializeUninstall: Boolean;
begin
  Result := CanReplaceApplication;
  if not Result then
    SuppressibleMsgBox(AppUnavailable, mbError, MB_OK, IDOK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Command, Target: String;
begin
  if (CurUninstallStep = usPostUninstall) and
     RegQueryStringValue(HKCU, StartupKey, StartupValue, Command) then begin
    Target := '"' + ExpandConstant('{app}\{#KyaraExe}') + '"';
    if CompareText(Copy(Command, 1, Length(Target)), Target) = 0 then
      RegDeleteValue(HKCU, StartupKey, StartupValue);
  end;
end;
