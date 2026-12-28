@echo off
REM ============================================================
REM  SVD Moderno - Build del .exe en Windows
REM  Genera "SVD Moderno.exe" con PyInstaller (ventana nativa).
REM  Requiero: Python 3.11+ en el PATH, Inno Setup (solo p/ el
REM  instalador final, opcional).
REM ============================================================
setlocal

cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python no encontrado en el PATH.
  pause & exit /b 1
)

echo === Creando entorno virtual .venv ===
if not exist .venv\Scripts\python.exe (
  python -m venv .venv
)
.venv\Scripts\python.exe -m pip install --upgrade pip

echo === Instalando dependencias ===
.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller pywebview firebase-admin

if errorlevel 1 (
  echo [ERROR] Fallo la instalacion de dependencias.
  pause & exit /b 1
)

echo === Verificando .env.local.enc ===
if not exist .env.local.enc (
  echo [ERROR] Falta .env.local.enc. Generalo con:  .venv\Scripts\python.exe make_env_enc.py
  pause & exit /b 1
)

echo === Descargando instalador WebView2 (opcional) ===
if not exist assets\ mkdir assets
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$urls = @('https://go.microsoft.com/fwlink/?linkid=2216861', 'https://go.microsoft.com/fwlink/?linkid=2216859'); " ^
  "foreach ($u in $urls) { try { Invoke-WebRequest -Uri $u -OutFile 'assets\webview2_installer_x64.exe' -UseBasicParsing; break } catch {} }"
REM Verificar que la descarga es un ejecutable PE valido (y no una pagina HTML)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$p='assets\webview2_installer_x64.exe'; " ^
  "if (Test-Path $p) { $b=[IO.File]::ReadAllBytes($p); " ^
  "if ($b.Length -gt 100KB -and $b[0] -eq 77 -and $b[1] -eq 90) { Write-Host 'OK: instalador WebView2 valido (' + $b.Length + ' bytes)' } else { Remove-Item $p; Write-Host 'AVISO: descarga invalida, descartada' } } else { Write-Host 'AVISO: no se descargo el instalador de WebView2' }"

echo === Compilando SVD Moderno.exe ===
set WV2=
if exist assets\webview2_installer_x64.exe set WV2=--add-data "assets\webview2_installer_x64.exe;assets"
if defined WV2 (
  .venv\Scripts\python.exe -m PyInstaller --noconsole ^
    --name "SVD Moderno" --onefile --windowed ^
    --add-data "templates;templates" ^
    --add-data "static;static" ^
    --add-data ".env.local.enc;." ^
    %WV2% ^
    --add-data "secrets;secrets" ^
    --add-data "db;db" ^
    --add-data "data;data" ^
    --collect-all flask ^
    --collect-all firebase_admin ^
    --collect-all cryptography ^
    --collect-all pywebview ^
    startup.py
) else (
  echo [AVISO] Sin instalador WebView2 valido; compilando sin el integrado.
  .venv\Scripts\python.exe -m PyInstaller --noconsole ^
    --name "SVD Moderno" --onefile --windowed ^
    --add-data "templates;templates" ^
    --add-data "static;static" ^
    --add-data ".env.local.enc;." ^
    --add-data "secrets;secrets" ^
    --add-data "db;db" ^
    --add-data "data;data" ^
    --collect-all flask ^
    --collect-all firebase_admin ^
    --collect-all cryptography ^
    --collect-all pywebview ^
    startup.py
)

if errorlevel 1 (
  echo [ERROR] PyInstaller fallo.
  pause & exit /b 1
)

echo === Verificando .env.local.enc dentro del binario ===
powershell -NoProfile -Command "$bytes = [IO.File]::ReadAllBytes('dist\SVD Moderno.exe'); $sig = [Text.Encoding]::UTF8.GetBytes('env.local.enc'); $found = $false; $i = 0; while ($i -lt ($bytes.Length - $sig.Length)) { if ($bytes[$i] -eq $sig[0] -and $bytes[$($i+1)] -eq $sig[1]) { $ok = $true; for ($j = 0; $j -lt $sig.Length; $j++) { if ($bytes[($i+$j)] -ne $sig[$j]) { $ok = $false; break } }; if ($ok) { $found = $true; break }; $i++ }; if (-not $found) { Write-Host '[ERROR] .env.local.enc no detectado en el binario' ; exit 1 } ; Write-Host 'OK: .env.local.enc esta empaquetado'"

echo.
echo ============================================================
echo  DONE. El ejecutable esta en:  dist\SVD Moderno.exe
echo  Para probar:  dist\SVD Moderno.exe
echo  Para el instalador: compilar installer.iss con Inno Setup
echo ============================================================
pause
