#!/usr/bin/env python3
"""
startup.py - Punto de entrada para el .exe empaquetado con PyInstaller.

- Busca .env.local.enc (empaquetado dentro del binario) y lo desencripta
  con Fernet.
- Las variables se cargan SOLO en memoria (os.environ). Nunca se escribe
  el .env en claro en disco.
- Lanza la aplicación Flask.
"""

import os
import sys
from pathlib import Path

# ─── CLAVE FERNET ────────────────────────────────────────────────────────
# Misma clave con la que se encriptó .env.local.enc. Queda embebida en el
# binario; si se rota, hay que regenerar .env.local.enc y recompilar.
FERNET_KEY = b'gTtx2hZny8f4uTidAkzY_kft2GKJFYJEUdFZY9RzMtw='
# ─────────────────────────────────────────────────────────────────────────

from cryptography.fernet import Fernet


def _log_dir() -> Path:
    """Donde guardar svd.log: junto al .exe (Windows) o en el cwd."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    return Path.cwd()


def _log(msg: str):
    print(msg, flush=True)
    try:
        with open(_log_dir() / 'svd.log', 'a', encoding='utf-8') as lf:
            from datetime import datetime
            lf.write(f"[{datetime.now().isoformat(timespec='seconds')}] {msg}\n")
    except Exception:
        pass


def find_env_enc() -> Path | None:
    """Busca .env.local.enc empaquetado en el binario o externo.

    Orden de búsqueda:
      1) _MEIPASS (datos empaquetados con --add-data ".env.local.enc:.")
      2) carpeta donde está el .exe (permitir rotar el .enc sin recompilar)
      3) al lado de startup.py (desarrollo con python3)
    """
    candidates = []

    if getattr(sys, '_MEIPASS', None):
        candidates.append(Path(sys._MEIPASS) / '.env.local.enc')
    if getattr(sys, 'frozen', False):
        candidates.append(Path(sys.executable).parent / '.env.local.enc')
    candidates.append(Path.cwd() / '.env.local.enc')
    candidates.append(Path(__file__).parent / '.env.local.enc')

    for p in candidates:
        if p.is_file():
            return p
    return None


def find_data(name: str, min_size: int = 0) -> Path | None:
    """Busca un asset empaquetado (assets/...) dentro del binario o en disco.

    Si el nombre termina en .exe, exige cabecera PE valida (MZ) para
    descartar paginas HTML de descargas rotas.
    """
    candidates = []
    if getattr(sys, '_MEIPASS', None):
        candidates.append(Path(sys._MEIPASS) / 'assets' / name)
    if getattr(sys, 'frozen', False):
        candidates.append(Path(sys.executable).parent / 'assets' / name)
    candidates.append(Path(__file__).parent / 'assets' / name)
    candidates.append(Path.cwd() / 'assets' / name)
    for p in candidates:
        if not p.is_file() or p.stat().st_size < min_size:
            continue
        if name.lower().endswith('.exe'):
            with open(p, 'rb') as f:
                if f.read(2) != b'MZ':
                    continue
        return p
    return None


def ensure_webview2():
    """Solo Windows: instala el runtime WebView2 con el instalador embebido.

    El bootstrapper es un no-op si el runtime ya existe (Win 11 lo trae).
    Si algo falla, se sigue adelante: la ventana pywebview avisará.
    """
    if sys.platform != 'win32':
        return
    src = find_data('webview2_installer_x64.exe')
    if src is None:
        _log("ℹ No hay instalador WebView2 embebido; se asume que ya está instalado.")
        return

    import shutil
    import subprocess
    import tempfile

    dst = Path(tempfile.gettempdir()) / 'svd-webview2' / 'webview2_installer.exe'
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    _log("Instalando WebView2 Runtime (silencioso)…")
    try:
        p = subprocess.Popen([str(dst), '/silent', '/install'])
        p.wait(timeout=300)
        _log(f"WebView2 installer exit={p.returncode}")
    except Exception as e:
        _log(f"⚠ No se pudo instalar WebView2: {e}")


def decrypt_env() -> bool:
    """Desencripta .env.local.enc y carga las variables en os.environ (solo memoria)."""
    enc_path = find_env_enc()
    if enc_path is None:
        _log("⚠ No se encontró .env.local.enc. Las variables de entorno quedan vacías.")
        return False

    f = Fernet(FERNET_KEY)
    try:
        decrypted = f.decrypt(enc_path.read_bytes())
    except Exception as e:
        _log(f"❌ Error al desencriptar {enc_path.name}: {e}")
        return False

    for line in decrypted.decode('utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if '=' not in line:
            continue
        key, _, value = line.partition('=')
        os.environ[key.strip()] = value.strip()

    n_vars = sum(1 for k in os.environ if k.startswith(('TURSO', 'FIREBASE', 'FLASK')))
    _log(f"✅ {enc_path.name} desencriptado: {n_vars} variables activas (solo en memoria).")
    return True


def ensure_work_dir():
    """Configura el directorio de trabajo y la estructura de datos.

    En binario: los archivos de solo lectura (templates, static, data,
    db, secrets) viven en _MEIPASS; los que se generan en runtime
    (imports/, PDFs) van al lado del .exe. En desarrollo: todo en el
    directorio del proyecto.
    """
    if getattr(sys, 'frozen', False):
        work = Path(sys.executable).parent
        work.mkdir(parents=True, exist_ok=True)
        os.chdir(work)
        base = Path(sys._MEIPASS)
    else:
        base = Path(__file__).parent
        os.chdir(base)

    for sub in ('imports', 'data', 'static'):
        target = (work if getattr(sys, 'frozen', False) else base) / sub
        target.mkdir(parents=True, exist_ok=True)
    if not getattr(sys, 'frozen', False):
        for sub in ('des', 'rep', 'ins', 'int'):
            (base / 'data' / sub).mkdir(parents=True, exist_ok=True)


def run_flask():
    """Arranca Flask y abre SVD Moderno en una ventana WebView nativa."""
    import threading
    import time

    try:
        import app as application
        _log("✅ app.py importado correctamente")
    except Exception as e:
        _log(f"❌ Error importando app.py: {type(e).__name__}: {e}")
        raise

    host = os.getenv('HOST', '127.0.0.1')
    port = int(os.getenv('PORT', '5000'))
    debug = os.getenv('FLASK_ENV', 'production') == 'development'
    url = f"http://{host}:{port}"

    def flask_thread():
        application.app.run(host=host, port=port, debug=False, use_reloader=False)

    _log(f"🚀 SVD Moderno iniciando en {url}")
    server = threading.Thread(target=flask_thread, daemon=True)
    server.start()

    if sys.platform == 'win32':
        try:
            import webview
            _log(f"✅ pywebview importado: {getattr(webview, '__file__', 'ok')}")

            # Esperar a que Flask responda antes de crear la ventana.
            import urllib.request
            for _ in range(30):
                try:
                    urllib.request.urlopen(url + '/login', timeout=1).close()
                    break
                except Exception:
                    time.sleep(0.25)

            window = webview.create_window(
                'SVD Moderno',
                url + '/login',
                width=1440,
                height=900,
                min_size=(1024, 700),
                text_select=False,
                confirm_close=True,
            )
            webview.start(debug=False)
            return
        except Exception as e:
            _log(f"❌ No se pudo abrir la ventana WebView nativa: {e}")

    # Diagnóstico: si WebView no está disponible, mantener Flask activo.
    # No se abre el navegador automáticamente; el usuario verá el problema
    # registrado en svd.log y podrá iniciar WebView2 desde el instalador.
    _log("⚠ WebView no disponible. El servidor Flask quedó activo sin ventana nativa.")
    while server.is_alive():
        time.sleep(1)


if __name__ == '__main__':
    decrypt_env()
    ensure_work_dir()

    # Garantizar que la base SQLite local exista junto al .exe antes de abrir login.
    try:
        import db as db_module
        db_module._get_conn().close()
        _log(f"✅ SQLite local: {db_module.DB_PATH}")
    except Exception as e:
        _log(f"❌ Error inicializando SQLite local: {type(e).__name__}: {e}")

    _log(f"Python={sys.version.split()[0]} plataforma={sys.platform} frozen={getattr(sys, 'frozen', False)}")
    _log(f"MEIPASS={getattr(sys, '_MEIPASS', '(no)}')} CWD={os.getcwd()}")
    _log(f"FIREBASE_API_KEY={'SI' if os.getenv('FIREBASE_API_KEY') else 'NO'} TURSO={'SI' if os.getenv('TURSO_URL') else 'NO'}")

    ensure_webview2()
    run_flask()
