#!/usr/bin/env python3
"""
Auto-updater para SVD Modern App
Revisa GitHub Releases y actualiza el ejecutable si hay una versión nueva.
"""
import os
import sys
import json
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

GITHUB_REPO = "VicenteLagos/SVD-Moderno"
CURRENT_VERSION = "1.0.0"  # Versión actual

def get_latest_release():
    """Obtiene la última release desde GitHub API."""
    try:
        url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
        req = urllib.request.Request(url, headers={"User-Agent": "SVD-Modern-App"})
        with urllib.request.urlopen(req, timeout=10) as response:
            return json.loads(response.read().decode())
    except Exception as e:
        print(f"Error al buscar actualización: {e}")
        return None

def get_version_from_release(release):
    """Extrae la versión del objeto release."""
    return release.get("tag_name", "1.0.0").lstrip("v")

def download_and_install(url, dest_path):
    """Descarga y extrae el ejecutable desde GitHub."""
    try:
        # Descargar zip
        with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp:
            tmp_path = tmp.name
        
        print(f"Descargando actualización desde: {url}")
        urllib.request.urlretrieve(url, tmp_path)
        
        # Extraer el .exe del zip
        with zipfile.ZipFile(tmp_path, 'r') as z:
            for name in z.namelist():
                if name.endswith('.exe') and 'svd-modern-app' in name:
                    print(f"Extrayendo: {name}")
                    z.extract(name, tempfile.gettempdir())
                    temp_exe = os.path.join(tempfile.gettempdir(), name)
                    
                    # Reemplazar ejecutable actual
                    shutil.copy2(temp_exe, dest_path)
                    os.remove(temp_exe)
                    return True
        
        # También buscar archivo directo (no en subcarpeta)
        with zipfile.ZipFile(tmp_path, 'r') as z:
            for name in z.namelist():
                if name.endswith('.exe'):
                    print(f"Extrayendo: {name}")
                    z.extract(name, tempfile.gettempdir())
                    temp_exe = os.path.join(tempfile.gettempdir(), name)
                    shutil.copy2(temp_exe, dest_path)
                    os.remove(temp_exe)
                    return True
        
        os.remove(tmp_path)
        return False
    except Exception as e:
        print(f"Error al instalar actualización: {e}")
        return False

def check_for_update(update_callback=None):
    """
    Verifica si hay actualización disponible.
    Retorna: (hay_actualizacion: bool, nueva_version: str)
    """
    release = get_latest_release()
    if not release:
        return False, CURRENT_VERSION
    
    latest_version = get_version_from_release(release)
    
    # Comparar versiones (formato: 1.0.0)
    try:
        current_parts = [int(x) for x in CURRENT_VERSION.split(".")]
        latest_parts = [int(x) for x in latest_version.split(".")]
        
        if latest_parts > current_parts:
            return True, latest_version, release
    except:
        pass
    
    return False, CURRENT_VERSION, None

def update_exe():
    """Actualiza el ejecutable descargando el asset del release."""
    if not getattr(sys, 'frozen', False):
        print("No se ejecuta como ejecutable - no se actualiza automáticamente")
        return False
    
    current_exe = sys.executable
    print(f"Ejecutable actual: {current_exe}")
    
    release = get_latest_release()
    if not release:
        print("No se pudo obtener información del release")
        return False
    
    # Buscar asset .exe en el release
    latest_version = get_version_from_release(release)
    assets = release.get("assets", [])
    
    exe_asset = None
    for asset in assets:
        name = asset.get("name", "")
        if name.endswith('.exe') and 'svd-modern-app' in name.lower():
            exe_asset = asset
            break
    
    if not exe_asset:
        print("No se encontró .exe en el release")
        return False
    
    download_url = exe_asset.get("browser_download_url", "")
    if not download_url:
        print("No se pudo obtener URL de descarga")
        return False
    
    print(f"Descargando: {download_url}")
    print(f"Actualizando a versión: {latest_version}")
    
    # Descargar a un archivo temporal
    temp_dir = tempfile.gettempdir()
    download_path = os.path.join(temp_dir, f"svd-modern-app-{latest_version}.exe")
    
    try:
        urllib.request.urlretrieve(download_url, download_path)
    except Exception as e:
        print(f"Error al descargar: {e}")
        return False
    
    # Reemplazar ejecutable actual (requiere privilegios si está en Program Files)
    try:
        # Renombrar exe actual como respaldo
        backup_path = current_exe + ".old"
        if os.path.exists(current_exe):
            shutil.move(current_exe, backup_path)
        
        # Mover nuevo exe
        shutil.move(download_path, current_exe)
        
        # Ejecutar nuevamente
        import time
        time.sleep(1)
        os.startfile(current_exe)
        
        # Cerrar la instancia actual
        os._exit(0)
        
    except Exception as e:
        print(f"Error al actualizar: {e}")
        # Restaurar backup si falla
        if os.path.exists(backup_path):
            shutil.move(backup_path, current_exe)
        return False

def check_update_simple():
    """
    Versión simple: solo muestra mensaje si hay actualización.
    Usado cuando no se puede actualizar automáticamente.
    """
    import webbrowser
    
    release = get_latest_release()
    if not release:
        return
    
    latest_version = get_version_from_release(release)
    current_parts = [int(x) for x in CURRENT_VERSION.split(".")]
    latest_parts = [int(x) for x in latest_version.split(".")]
    
    if latest_parts > current_parts:
        print(f"¡Hay actualización disponible! ({latest_version})")
        # Abrir página de releases en el navegador
        releases_url = f"https://github.com/{GITHUB_REPO}/releases"
        webbrowser.open(releases_url)
        return True
    
    return False

if __name__ == "__main__":
    # Para testing
    print(f"Versión actual: {CURRENT_VERSION}")
    hay_update, nueva_ver, release = check_for_update()
    
    if hay_update:
        print(f"Nueva versión disponible: {nueva_ver}")
        print(f"URL: {release.get('html_url', '')}")
    else:
        print("La app está actualizada")