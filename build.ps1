# build.ps1 - Script de build para Windows
# Ejecutar en PowerShell: Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned; .\build.ps1

# Crear entorno virtual limpio (si no existe)
if (-not (Test-Path "venv")) {
    python -m venv venv
}

# Activar entorno virtual
.\venv\Scripts\Activate.ps1

# Instalar dependencias
Write-Host "Instalando dependencias..." -ForegroundColor Cyan
pip install --upgrade pip --quiet
pip install pyinstaller --quiet
pip install -r requirements.txt

# Generar version.txt embebido (lo usa el auto-updater). En build manual
# local usamos 0.0.0; el build de CI lo reemplaza por el tag de la release.
if (-not (Test-Path "version.txt")) {
    Set-Content -Path "version.txt" -Value "0.0.0" -Encoding ascii
}

# Build del ejecutable
Write-Host "`nGenerando ejecutable..." -ForegroundColor Cyan
pyinstaller app.py --name svd-modern-app --windowed --onefile --clean --noconfirm --icon svd-modern-app.ico --add-data "templates;templates" --add-data "static;static" --add-data "parsers;parsers" --add-data "version.txt;." --collect-all reportlab

# Resultado
if (Test-Path "dist\svd-modern-app.exe") {
    $size = (Get-Item "dist\svd-modern-app.exe").Length / 1MB
    Write-Host ""
    Write-Host "✅ Build completado!" -ForegroundColor Green
    Write-Host "Ejecutable: $(Resolve-Path 'dist\svd-modern-app.exe')" -ForegroundColor Cyan
    Write-Host "Tamaño: $([math]::Round($size, 1)) MB" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "📁 Para distribuir, copia toda la carpeta 'dist' o solo el .exe" -ForegroundColor Yellow
} else {
    Write-Host "`n❌ Error: Ejecutable no generado" -ForegroundColor Red
}