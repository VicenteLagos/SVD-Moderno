#!/usr/bin/env python3
"""
Script de build para crear el ejecutable de Windows usando PyInstaller.

Ejecutar en Windows:
    python build_windows.py

Requiere:
    pip install pyinstaller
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
    for d in ['build', 'dist', '__pycache__']:
        p = base_dir / d
        if p.exists():
            shutil.rmtree(p)
    
    # Parámetros de PyInstaller - usando comandos directos
    # Nota: --add-data usa formato "src;dest" en Windows y "src:dest" en Unix
    # usamos ':' como funciona en ambos y PyInstaller lo interpreta correctamente
    
    cmd = [
        "pyinstaller",
        "app.py",
        "--name", "svd-modern-app",
        "--windowed",  # Sin consola (app de escritorio)
        "--onefile",   # Todo en un solo ejecutable
        "--clean",
        "--noconfirm",
        f"--add-data", f"templates:templates",
        f"--add-data", f"static:static",
        f"--add-data", f"parsers:parsers",
        f"--add-data", f"db:db",
        f"--add-data", f"data:data",
    ]
    
    print(f"Ejecutando: {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=base_dir)
    
    if result.returncode == 0:
        print("\n✅ Build completado!")
        exe_path = base_dir / "dist" / "svd-modern-app.exe"
        if exe_path.exists():
            print(f"Ejecutable listo: {exe_path}")
            print(f"Tamaño: {exe_path.stat().st_size / (1024*1024):.1f} MB")
        else:
            print("Nota: el ejecutable está en dist/svd-modern-app")
    else:
        print(f"\n❌ Error en el build: {result.returncode}")
        sys.exit(1)

if __name__ == "__main__":
    run_build()