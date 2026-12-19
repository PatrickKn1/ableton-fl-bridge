; SPDX-License-Identifier: GPL-3.0-or-later
; The Windows installer, for Inno Setup 6.3 or newer. Built by setup\build.ps1.
#ifndef Version
  #define Version "0.0.0"
#endif
#define Name "Ableton FL Bridge"

[Setup]
AppId={{6E0C1B52-5D0A-4B7B-9C55-3C0E5C2A7F41}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name} {#Version}
AppPublisher=PatrickKn1
AppPublisherURL=https://github.com/PatrickKn1/ableton-fl-bridge
AppSupportURL=https://github.com/PatrickKn1/ableton-fl-bridge/issues
DefaultDirName={autopf}\{#Name}
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\build
OutputBaseFilename=AbletonFLBridge-Setup-{#Version}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
SetupLogging=yes
UninstallDisplayName={#Name}
UninstallDisplayIcon={app}\bridge.ico
SetupIconFile=..\assets\bridge.ico
WizardSmallImageFile=..\assets\installer.bmp

[Messages]
WelcomeLabel2=This installs [name/ver].%n%nIt opens Ableton clips in FL Studio's piano roll with one button.%n%nClose Ableton Live first if it is open.

[Files]
; the first two are also used before installing, to look for Ableton Live and FL Studio
Source: "..\build\runtime\*"; DestDir: "{app}\runtime"; Flags: ignoreversion
Source: "locate.py"; DestDir: "{app}\setup"; Flags: ignoreversion
Source: "install.py"; DestDir: "{app}\setup"; Flags: ignoreversion
Source: "..\helper\*"; DestDir: "{app}\helper"; Excludes: "__pycache__,config.json"; Flags: ignoreversion
Source: "..\ableton\FL_Bridge\*.py"; DestDir: "{app}\ableton\FL_Bridge"; Flags: ignoreversion
Source: "..\fl\*"; DestDir: "{app}\fl"; Flags: ignoreversion
Source: "..\preset\*"; DestDir: "{app}\preset"; Flags: ignoreversion
Source: "..\docs\guide.html"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\assets\bridge.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userstartup}\{#Name}"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\helper\bridge_helper.pyw"""; WorkingDir: "{app}\helper"; IconFilename: "{app}\bridge.ico"; Comment: "The buttons that open Ableton clips in FL Studio's piano roll"
Name: "{userprograms}\{#Name} guide"; Filename: "{app}\guide.html"; IconFilename: "{app}\bridge.ico"

[Run]
Filename: "{app}\guide.html"; Description: "Open the guide"; Flags: postinstall shellexec nowait skipifsilent

[Code]
var
  Found, VstFolder: String;
  WasPlaced: Boolean;

function Value(Key: String): String;
begin
  Result := GetIniString('found', Key, '', Found);
end;

function Lines(Text: String): String;
begin
  Result := Text;
  StringChangeEx(Result, '|', #13#10#13#10, True);
end;

function Line(Title, Version: String): String;
begin
  if Version = '' then Version := 'not found';
  Result := Title + ': ' + Version + #13#10;
end;

{ Nothing is installed unless both programs are there. Silent installs stop too, with exit code 1. }
function InitializeSetup(): Boolean;
var
  Base, Text: String;
  Code: Integer;
begin
  Result := False;
  Base := ExpandConstant('{tmp}') + '\{app}';
  Found := ExpandConstant('{tmp}\found.ini');
  ExtractTemporaryFiles('{app}\runtime\*');
  ExtractTemporaryFiles('{app}\setup\locate.py');
  if not Exec(Base + '\runtime\pythonw.exe', '"' + Base + '\setup\locate.py" "' + Found + '"', '', SW_HIDE, ewWaitUntilTerminated, Code)
    or (Value('done') <> '1') then
  begin
    Log('The check did not run, code ' + IntToStr(Code));
    SuppressibleMsgBox('Setup could not check which programs are on this PC, so nothing was installed.', mbCriticalError, MB_OK, IDOK);
    Exit;
  end;
  Log('Ableton Live ' + Value('live_version') + ' at ' + Value('live'));
  Log('FL Studio ' + Value('fl_version') + ' at ' + Value('fl') + ', plug-in in ' + Value('plugin'));
  VstFolder := Value('plugin');
  if Value('stop') <> '' then
  begin
    Text := Lines(Value('stop'));
    Log('Not installing: ' + Value('stop'));
    SuppressibleMsgBox(Text + #13#10#13#10 + 'Nothing was installed.', mbCriticalError, MB_OK, IDOK);
    Exit;
  end;
  if Value('warn') <> '' then
  begin
    Log('Warned: ' + Value('warn'));
    if SuppressibleMsgBox(Lines(Value('warn')) + #13#10#13#10 + 'Install anyway?', mbConfirmation, MB_YESNO, IDYES) <> IDYES then Exit;
  end;
  Result := True;
end;

function UpdateReadyMemo(Space, NewLine, UserInfo, Dir, SetupType, Components, Group, Tasks: String): String;
begin
  Result := 'Found on this PC:' + NewLine + Space + Line('Ableton Live', Value('live_version')) + Space + Line('FL Studio', Value('fl_version'))
    + NewLine + Dir;
end;

{ The buttons run all the time, and their files cannot be replaced while they do. }
procedure CloseButtons();
var
  Window: HWND;
  Tries: Integer;
begin
  for Tries := 1 to 100 do
  begin
    Window := FindWindowByClassName('AbletonFLBridge');
    if Window = 0 then Break;
    PostMessage(Window, $10, 0, 0);
    Sleep(50);
  end;
  if Tries > 1 then Sleep(300);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CloseButtons();
  Result := '';
end;

procedure CurStepChanged(Step: TSetupStep);
var
  Report: String;
  Why: AnsiString;
  Code: Integer;
begin
  if Step <> ssPostInstall then Exit;
  Report := ExpandConstant('{tmp}\report.txt');
  WasPlaced := Exec(ExpandConstant('{app}\runtime\pythonw.exe'), ExpandConstant('"{app}\setup\install.py" --report "') + Report + '"', '',
    SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
  if WasPlaced then
  begin
    { started here and not in [Run], which is worked through before this step knows whether all went well }
    if not Exec(ExpandConstant('{app}\runtime\pythonw.exe'), ExpandConstant('"{app}\helper\bridge_helper.pyw" --replace'), ExpandConstant('{app}\helper'),
      SW_SHOWNORMAL, ewNoWait, Code) then Log('The buttons could not be started, code ' + IntToStr(Code));
    Exit;
  end;
  if not LoadStringFromFile(Report, Why) then Why := 'Code ' + IntToStr(Code);
  Log('Placing the files failed: ' + String(Why));
  SuppressibleMsgBox('The bridge could not be added to Ableton and FL Studio:' + #13#10#13#10 + String(Why), mbCriticalError, MB_OK, IDOK);
end;

{ Exit code 4 tells a silent caller that the files are there but the bridge is not in place. }
function GetCustomSetupExitCode(): Integer;
begin
  if WasPlaced then Result := 0 else Result := 4;
end;

procedure CurPageChanged(Page: Integer);
var
  Text: String;
begin
  if (Page <> wpFinished) or not WasPlaced then Exit;
  Text := 'Three steps are left, once, in Ableton Live:' + #13#10#13#10
    + '1.  Restart Ableton if it was open, then choose Options > Settings.' + #13#10#13#10
    + '2.  Tempo & MIDI: pick FL_Bridge in an empty Control Surface row.' + #13#10#13#10;
  if VstFolder <> '' then
    Text := Text + '3.  Plug-Ins: set "VST2 Plug-In Custom Folder" to' + #13#10 + '     ' + VstFolder + #13#10 + '     and switch on "Use VST2 Plug-In Custom Folder".'
      + #13#10#13#10 + 'The guide shows these steps with pictures.';
  WizardForm.FinishedLabel.AutoSize := False;
  WizardForm.FinishedLabel.Height := ScaleY(210);
  WizardForm.FinishedLabel.Caption := Text;
  WizardForm.RunList.Top := WizardForm.FinishedLabel.Top + WizardForm.FinishedLabel.Height + ScaleY(4);
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Code: Integer;
begin
  if Step <> usUninstall then Exit;
  CloseButtons();
  Exec(ExpandConstant('{app}\runtime\pythonw.exe'), ExpandConstant('"{app}\setup\install.py" --remove'), '', SW_HIDE, ewWaitUntilTerminated, Code);
  Log('Taken out of Ableton and FL Studio, code ' + IntToStr(Code));
end;
