#ifndef AppVersion
  #error AppVersion must be set
#endif

[Setup]
AppId=lig-lang.LIG
AppName=LIG
AppVersion={#AppVersion}
AppPublisher=lig-lang
AppPublisherURL=https://github.com/lig-lang/lig
DefaultDirName={localappdata}\Programs\LIG
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesEnvironment=yes
OutputDir=..\..\dist
OutputBaseFilename=lig-{#AppVersion}-windows-x86_64-setup
Compression=lzma2/fast
SolidCompression=yes

[Files]
Source: "..\..\rust\target\release\lig.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\stdlib\*"; DestDir: "{app}\stdlib"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "README,README.*"
Source: "..\..\examples\*"; DestDir: "{app}\examples"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "README,README.*"

Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\THIRD-PARTY-NOTICES"; DestDir: "{app}"; Flags: ignoreversion

[Code]
function WithoutAppPath(Value: string; Directory: string): string;
var
  Part: string;
  Separator: Integer;
  KeepPart: Boolean;
begin
  Result := '';
  KeepPart := False;
  repeat
    Separator := Pos(';', Value);
    if Separator = 0 then
      Part := Value
    else
      Part := Copy(Value, 1, Separator - 1);
    if CompareText(Trim(Part), Directory) <> 0 then
    begin
      if KeepPart then
        Result := Result + ';';
      Result := Result + Part;
      KeepPart := True;
    end;
    Delete(Value, 1, Separator);
  until Separator = 0;
end;

procedure UpdateUserPath(Installing: Boolean);
var
  Previous, Updated, Directory: string;
begin
  Directory := ExpandConstant('{app}');
  Previous := '';
  RegQueryStringValue(HKCU, 'Environment', 'Path', Previous);
  Updated := WithoutAppPath(Previous, Directory);
  if Installing then
  begin
    if Updated <> '' then
      Updated := Directory + ';' + Updated
    else
      Updated := Directory;
  end;
  if (Updated <> Previous) and
    not RegWriteExpandStringValue(HKCU, 'Environment', 'Path', Updated) then
    RaiseException('Could not update the user PATH.');
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    UpdateUserPath(True);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    UpdateUserPath(False);
end;
