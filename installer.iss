; ============================================================
;  SAG Track - Script de Inno Setup
;  IMPORTANTE: ejecutar ISCC desde la raiz del proyecto para
;  que las rutas relativas a assets/ y dist/ resuelvan bien:
;      iscc installer.iss
;  Primero genera dist\SAG Track.exe con build_windows.bat.
; ============================================================

#define ExeName "SAG Track.exe"

[Setup]
AppName=SAG Track
AppVersion=1.0
AppPublisher=SVD
DefaultDirName={autopf}\SAG Track
DefaultFileName=SVD-Modern-Setup.exe
OutputDir=output
OutputBaseFilename=SVD-Modern-Setup
ArchitecturesInstallableIn64BitMode=x64
ArchitecturesAllowed=x64
PrivilegesRequired=lowest
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\{#ExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "webview2"; Description: "Install WebView2 Runtime (required for the native window)"; Flags: checked
Name: "launch"; Description: "Launch SAG Track after installation"; Flags: checked

[Files]
; El .exe ya trae embebido .env.local.enc y (si se descargo) el instalador WebView2
Source: "dist\{#ExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "assets\webview2_installer_x64.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: HasWebView2Installer

[Icons]
Name: "{autodesktop}\SAG Track"; Filename: "{app}\{#ExeName}"
Name: "{autoprograms}\SAG Track"; Filename: "{app}\{#ExeName}"

[Run]
Filename: "{tmp}\webview2_installer_x64.exe"; Parameters: "/silent /install"; StatusMsg: "Installing WebView2 Runtime..."; Tasks: webview2; Check: HasWebView2Installer
Filename: "{app}\{#ExeName}"; StatusMsg: "Launching SAG Track..."; Tasks: launch; Flags: nowait postinstall skipifsilent

[Messages]
SetupAppTitle=SAG Track Setup

[Code]
// Resuelve relativo al directorio donde se ejecuto ISCC (raiz del proyecto)
function HasWebView2Installer: Boolean;
begin
  Result := FileExists('assets\webview2_installer_x64.exe');
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    // Nada por hacer: [Run] ya gestiona el lanzamiento opcional
  end;
end;
