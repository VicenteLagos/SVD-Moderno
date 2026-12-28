; ============================================================
;  SVD Moderno - Script de Inno Setup
;  IMPORTANTE: ejecutar ISCC desde la raiz del proyecto para
;  que las rutas relativas a assets/ y dist/ resuelvan bien:
;      iscc installer.iss
;  Primero genera dist\SVD Moderno.exe con build_windows.bat.
; ============================================================

#define ExeName "SVD Moderno.exe"

[Setup]
AppName=SVD Moderno
AppVersion=1.0
AppPublisher=SVD
DefaultDirName={autopf}\SVD Moderno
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
Name: "webview2"; Description: "Install WebView2 Runtime (required for the app window)"; Flags: unchecked
Name: "launch"; Description: "Launch SVD Moderno after installation"; Flags: unchecked

[Files]
; El .exe ya trae embebido .env.local.enc y (si se descargo) el instalador WebView2
Source: "dist\{#ExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "assets\webview2_installer_x64.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: HasWebView2Installer

[Icons]
Name: "{autodesktop}\SVD Moderno"; Filename: "{app}\{#ExeName}"
Name: "{autoprograms}\SVD Moderno"; Filename: "{app}\{#ExeName}"

[Run]
Filename: "{tmp}\webview2_installer_x64.exe"; Parameters: "/silent /install"; StatusMsg: "Installing WebView2 Runtime..."; Tasks: webview2; Check: HasWebView2Installer
Filename: "{app}\{#ExeName}"; StatusMsg: "Launching SVD Moderno..."; Tasks: launch; Flags: nowait postinstall skipifsilent

[Messages]
SetupAppTitle=SVD Moderno Setup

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
