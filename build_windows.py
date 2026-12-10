#!/usr/bin/env python3
"""
Script de build para crear el ejecutable de Windows usando PyInstaller.

Ejecutar en Windows:
    python build_windows.py

Requiere:
    pip install pyinstaller

El ejecutable generado lleva incrustado el icono del sello (svd-modern-app.ico).
"""
import subprocess
import sys
import os
import shutil
from pathlib import Path

def run_build():
    """Genera el ejecutable con PyInstaller."""

    base_dir = Path(__file__).parent

    # Limpiar builds anteriores
    for d in ['build', 'dist']:
        p = base_dir / d
        if p.exists():
            shutil.rmtree(p)

    # PyInstaller usa "src;dest" en Windows y "src:dest" en Unix.
    # Al compilar cruzado (Wine / mingw-python), la plataforma del
    # intérprete Python es la que manda:
    sep = ";" if sys.platform.startswith("win") else ":"

    # Directorios de datos a incluir (solo los que existan)
    data_dirs = []
    for name in ['templates', 'static', 'parsers', 'db', 'data']:
        if (base_dir / name).is_dir():
            data_dirs += ["--add-data", f"{name}{sep}{name}"]

    # version.txt embebido (lo usa el auto-updater para saber su versión).
    # En build local de desarrollo usamos 0.0.0; en CI lo genera el tag.
    version_file = base_dir / "version.txt"
    if not version_file.exists():
        version_file.write_text("0.0.0", encoding="utf-8")
    data_dirs += ["--add-data", f"version.txt{sep}."]

    # Icono incrustado en el .exe
    cmd = [
        "pyinstaller",
        "app.py",
        "--name", "svd-modern-app",
        "--windowed",  # Sin consola (app de escritorio)
        "--onefile",   # Todo en un solo ejecutable
        "--clean",
        "--noconfirm",
        # reportlab genera el informe PDF; --collect-all incluye sus fuentes,
        # CMaps y submódulos para que el .exe pueda exportar el PDF.
        "--collect-all", "reportlab",
    ]
    if (base_dir / "svd-modern-app.ico").exists():
        cmd += ["--icon", "svd-modern-app.ico"]
    cmd += data_dirs

    print(f"Ejecutando: {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=base_dir)

    if result.returncode == 0:
        print("\n✅ Build completado!")
        # En Windows el resultado es dist\svd-modern-app.exe,
        # en Linux dist/svd-modern-app
        for candidate in [base_dir / "dist" / "svd-modern-app.exe",
                          base_dir / "dist" / "svd-modern-app"]:
            if candidate.exists():
                print(f"Ejecutable listo: {candidate}")
                print(f"Tamaño: {candidate.stat().st_size / (1024*1024):.1f} MB")
                break
        else:
            print("Nota: el ejecutable está en dist/")
    else:
        print(f"\n❌ Error en el build: {result.returncode}")
        sys.exit(1)

if __name__ == "__main__":
    run_build()
