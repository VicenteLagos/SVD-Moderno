#!/usr/bin/env python3
"""
Auto-updater para SVD Modern App
Revisa GitHub Releases para detectar si hay una versión más nueva.

NO abre el navegador por sí solo. Devuelve el estado de forma silenciosa
para que la interfaz web decida cómo notificar al usuario (banner opcional).
"""
import json
import sys
import urllib.request
from pathlib import Path

GITHUB_REPO = "VicenteLagos/SVD-Moderno"
RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"


def _local_version() -> str:
    """Versión del ejecutable en curso.

    En el build de PyInstaller se embebe un `version.txt` (generado en CI a
    partir del tag). Aquí lo leemos. En desarrollo o si falta, caemos a
    `0.0.0` para no generar falsos positivos.
    """
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "version.txt")
    candidates.append(Path(__file__).parent / "version.txt")
    for p in candidates:
        try:
            if p.exists():
                v = p.read_text(encoding="utf-8").strip()
                if v:
                    return v
        except Exception:
            pass
    return "0.0.0"


CURRENT_VERSION = _local_version()


def get_latest_release():
    """Obtiene la última release desde GitHub API. Devuelve dict o None."""
    try:
        url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
        req = urllib.request.Request(url, headers={"User-Agent": "SVD-Modern-App"})
        with urllib.request.urlopen(req, timeout=10) as response:
            return json.loads(response.read().decode())
    except Exception:
        return None


def get_version_from_release(release) -> str:
    """Extrae la versión (tag) de un objeto release, sin el prefijo 'v'."""
    tag = release.get("tag_name", "0.0.0")
    return tag.lstrip("v")


def _version_tuple(v: str):
    """'1.2.3' -> (1, 2, 3). Devuelve (0,) si no parsea."""
    try:
        return tuple(int(x) for x in v.split("."))
    except Exception:
        return (0,)


def check_update_silent() -> dict:
    """Comproba si hay versión nueva SIN abrir navegador.

    Devuelve un dict con:
      update_available (bool)
      current_version  (str)
      latest_version   (str o None)
      url              (str)  página de releases para descargar
      ok               (bool) si la comprobación pudo realizarse
    """
    result = {
        "update_available": False,
        "current_version": CURRENT_VERSION,
        "latest_version": None,
        "url": RELEASES_URL,
        "ok": False,
    }

    release = get_latest_release()
    if not release:
        return result

    result["ok"] = True
    latest = get_version_from_release(release)
    result["latest_version"] = latest
    if _version_tuple(latest) > _version_tuple(CURRENT_VERSION):
        result["update_available"] = True
    return result


if __name__ == "__main__":
    info = check_update_silent()
    print(json.dumps(info, indent=2, ensure_ascii=False))
