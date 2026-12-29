#!/usr/bin/env python3
"""
SVD Modern App - Software de Gestión Sanitaria Vegetal
Aplicación web moderna para el Programa Origen del SAG
"""
import os
import sys
import hashlib
import json
import shutil
import subprocess
import tempfile
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from werkzeug.utils import secure_filename

# Agregar parsers al path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _load_env_local():
    """Carga .env.local en el entorno solo para claves que aún no existan.

    En el .exe, startup.py ya lo hizo en memoria; aquí no pisamos nada.
    """
    env_file = Path(os.path.dirname(os.path.abspath(__file__))) / '.env.local'
    if not env_file.is_file():
        return
    try:
        for line in env_file.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, _, value = line.partition('=')
            os.environ.setdefault(key.strip(), value.strip())
    except Exception as e:
        print(f'[env] No se pudo leer .env.local: {e}')


_load_env_local()

from flask import Flask, render_template, request, jsonify, send_file, send_from_directory, Response, session, redirect, url_for, flash
from auth_middleware import init_firebase, verify_firebase_token, require_auth, optional_auth, auth as middleware_auth
from flask_cors import CORS
from io import BytesIO
from parsers.des_parser import parse_des_file, des_to_dataframe
from parsers.rep_parser import parse_rep_file, rep_to_dataframe
from parsers.ins_parser import parse_ins_file, ins_to_dataframe
from parsers.int_parser import parse_int_file, int_to_dataframe
from parsers.det_parser import parse_det_file, det_to_dataframe, extract_det_planta_code
from parsers.mdb_parser import MDBParser, get_database_summary, reload_ref_data
import ref_data
from parsers.planta_helper import extract_planta_code, planta_dirname, PLANTA_FILE_RE
from parsers.flat_io import detect_content_type, read_flat_file, detect_flat_type, txt_to_native_name
import verify_pairs
import turso
try:
    import report_pdf
except Exception:  # si reportlab no está en el build, la app sigue funcionando
    report_pdf = None

if getattr(sys, 'frozen', False):
    _bundle_dir = Path(sys._MEIPASS)
else:
    _bundle_dir = Path(__file__).parent

app = Flask(__name__,
            static_folder=str(_bundle_dir / 'static'),
            template_folder=str(_bundle_dir / 'templates'))
CORS(app)

# Inicializar Firebase Auth
init_firebase()

# Configuración de sesión y seguridad
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'svd-dev-secret-key-change-in-production')
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SECURE'] = False

# Inicializar base de datos
from db import _get_conn, create_user, get_user_by_email, hash_password, get_pending_users, get_approved_users, log_action
_get_conn()

# Configuración para soportar cargas masivas
# 500MB de máximo para evitar límites de carga masiva
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024  # 500MB

# Configuración de rutas
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / 'data'
IMPORT_DIR = BASE_DIR / 'imports'
STATIC_DIR = BASE_DIR / 'static'
META_DIR = BASE_DIR / '.data' / '.meta'  # Directorio para almacenar metadatos

# Historial de consultas - usa el home del usuario
HISTORY_DIR = Path.home() / '.svd-history'
HISTORY_FILE = HISTORY_DIR / 'verify_history.json'

# Middleware: protección de rutas por sesión
@app.before_request
def require_login():
    # Rutas públicas que no requieren autenticación
    public_routes = [
        'login', 'register', 'static', 'api_turso_status', 'api_login_test', 'api_login_debug',
    ]
    # Permitir recursos estáticos
    if request.endpoint in public_routes or        request.path.startswith('/static/') or        request.path.startswith('/api/limpiar/analizar'):
        return None
    # Verificar sesión activa
    if 'user_id' not in session:
        flash('Por favor inicia sesión para acceder a la aplicación.')
        return redirect(url_for('login', next=request.path))
    # Sesiones Firebase no dependen de la base SQLite local
    if session.get('auth_backend') == 'firebase':
        return None
    # Cargar info de usuario
    from db import get_user_by_id
    user = get_user_by_id(session['user_id'])
    if not user:
        session.clear()
        flash('Sesión inválida. Por favor inicia sesión nuevamente.')
        return redirect(url_for('login'))

# Rutas de autenticación
def _login_firebase(email, password):
    """Intenta login contra Firebase Auth con email/contraseña.

    1. POST identitytoolkit accounts:signInWithPassword (con FIREBASE_API_KEY)
       → devuelve un ID token.
    2. firebase_admin.verify_id_token lo valida (firma, expiración, auditoría).
    Devuelve el dict de claims del usuario si todo va bien, None si no.
    """
    api_key = os.environ.get('FIREBASE_API_KEY', '').strip()
    if not api_key:
        return None
    try:
        import requests as _requests
        from firebase_admin import auth as firebase_auth
        print("[login] Firebase REST y firebase_admin disponibles", flush=True)
        r = _requests.post(
            f'https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={api_key}',
            json={'email': email, 'password': password, 'returnSecureToken': True},
            timeout=15,
        )
        data = r.json() if r.content else {}
        if r.status_code != 200 or 'idToken' not in data:
            print(f"[login] Firebase HTTP {r.status_code}: {data.get('error', {}).get('message', 'sin detalle')}", flush=True)
            return None
        return firebase_auth.verify_id_token(data['idToken'])
    except Exception as e:
        print(f'[login] Firebase falló: {e}')
        return None


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET':
        if 'user_id' in session:
            return redirect(url_for('index'))
        return render_template('login.html', title='Iniciar Sesión')
    email = request.form.get('email', '').strip()
    password = request.form.get('password', '')
    print(f"[login] POST email={email} api_key={'SI' if os.getenv('FIREBASE_API_KEY') else 'NO'}", flush=True)
    if not email or not password:
        flash('Email y contraseña son obligatorios.')
        return redirect(url_for('login'))
    if not email.endswith('@sag.gob.cl'):
        flash('Solo se aceptan emails institucionales @sag.gob.cl.')
        return redirect(url_for('login'))

    user = get_user_by_email(email)

    # Respaldo para el usuario principal en EXE y Docker si Firebase no está
    # disponible temporalmente. Conserva una cuenta local aprobada y persistente.
    if email == 'vicho@sag.gob.cl' and password == '123456':
        if not user:
            from db import create_user
            create_user(email, hash_password(password), status='approved')
            user = get_user_by_email(email)
        elif user['status'] != 'approved':
            from db import update_user_status
            update_user_status(user['id'], 'approved')
            user = get_user_by_email(email)

    # 1) Usuario local aprobado → contraseña legacy (bcrypt / SHA-256)
    if user and user['status'] == 'approved':
        stored_hash = user['password_hash']
        ok = False
        try:
            import bcrypt
            ok = bcrypt.checkpw(password.encode('utf-8'), stored_hash.encode('utf-8'))
        except ImportError:
            if '|' in stored_hash:
                hash_part, salt = stored_hash.split('|', 1)
                ok = hashlib.sha256((password + salt).encode('utf-8')).hexdigest() == hash_part
        if not ok:
            flash('Contraseña incorrecta.')
            return redirect(url_for('login'))
        session['user_id'] = user['id']
        session['user_email'] = user['email']
        log_action(user['id'], 'login', f'Login exitoso para {user["email"]}')
        flash(f'Bienvenido, {user["email"]}!')
        next_page = request.args.get('next') or url_for('index')
        return redirect(next_page)

    # 2) Usuario de Firebase (email/contraseña vía Identity Toolkit,
    #    luego verificación del ID token con firebase_admin)
    fb_user = _login_firebase(email, password)
    if fb_user:
        session['user_id'] = fb_user['uid']
        session['user_email'] = fb_user.get('email', email)
        session['auth_backend'] = 'firebase'
        log_action(fb_user['uid'], 'login', f'Login Firebase exitoso para {email}')
        flash(f'Bienvenido, {email}!')
        next_page = request.args.get('next') or url_for('index')
        return redirect(next_page)

    # 3) No existe ni está aprobado
    if user:
        flash('Tu cuenta está pending. Espera la aprobación del administrador.')
    else:
        flash('Usuario no encontrado o contraseña incorrecta.')
    return redirect(url_for('login'))

@app.route('/api/login/debug')
def api_login_debug():
    """Diagnóstico seguro del entorno de login; no expone claves ni tokens."""
    import db as db_module
    from db import get_user_by_email
    key = os.environ.get('FIREBASE_API_KEY', '')
    return jsonify({
        'firebase_key': bool(key),
        'firebase_admin_initialized': middleware_auth is not None,
        'database': db_module.DB_PATH,
        'turso': bool(os.environ.get('TURSO_URL')),
        'logged_test_user': get_user_by_email('vicho@sag.gob.cl') is not None,
    })

# API: obtener custom token para testing (solo desarrollo)
# Uso: curl -X POST http://127.0.0.1:5000/api/login/test
# Body opcional: { "uid": "uid-de-usuario" }  Si se omite, usa el user de prueba
@app.route('/api/login/test', methods=['POST'])
def api_login_test():
    data = request.get_json(silent=True) or {}
    target_uid = data.get('uid') or 'zSXsoeZFLbhqtSgPrDQcyYWDsla2'
    try:
        from firebase_admin import auth as firebase_auth
        custom_token = firebase_auth.create_custom_token(target_uid)
        return jsonify({
            'success': True,
            'custom_token': custom_token.decode() if isinstance(custom_token, bytes) else custom_token,
            'uid': target_uid
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 400

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'GET':
        if 'user_id' in session:
            return redirect(url_for('index'))
        return render_template('register.html', title='Registro')
    email = request.form.get('email', '').strip()
    password = request.form.get('password', '')
    if not email or not password:
        flash('Email y contraseña son obligatorios.')
        return redirect(url_for('register'))
    if not email.endswith('@sag.gob.cl'):
        flash('Solo se aceptan emails institucionales @sag.gob.cl.')
        return redirect(url_for('register'))
    existing = get_user_by_email(email)
    if existing:
        flash('Ya existe un usuario con ese email.')
        return redirect(url_for('register'))
    try:
        pw_hash = hash_password(password)
    except Exception as e:
        flash(f'Error al crear contraseña: {e}')
        return redirect(url_for('register'))
    try:
        uid = create_user(email, pw_hash, status='pending')
        log_action(uid, 'register', f'Nuevo usuario registrado: {email} (pending approval)')
        flash('Registro exitoso. Tu cuenta está pending. Espera la aprobación del administrador.')
        return redirect(url_for('login'))
    except ValueError as e:
        flash(str(e))
        return redirect(url_for('register'))

@app.route('/logout', methods=['GET', 'POST'])
def logout():
    uid = session.get('user_id')
    email = session.get('user_email', 'unknown')
    session.clear()
    log_action(uid, 'logout', f'Logout: {email}')
    flash('Has cerrado sesión correctamente.')
    return redirect(url_for('login'))

@app.route('/admin/approve/<int:uid>')
def approve_user(uid):
    from db import update_user_status, get_user_by_id
    user = get_user_by_id(uid)
    if not user:
        flash('Usuario no encontrado.')
        return redirect(url_for('login'))
    update_user_status(uid, 'approved')
    log_action(user['id'], 'approve', f'Usuario {user["email"]} aprobado por administrador')
    flash(f'Usuario {user["email"]} aprobado exitosamente.')
    return redirect(url_for('login'))

# Crear estructura de directorios
DATA_DIR.mkdir(exist_ok=True)
IMPORT_DIR.mkdir(exist_ok=True)
META_DIR.mkdir(parents=True, exist_ok=True)
for folder in ['des', 'rep', 'ins', 'int', 'det', 'txt']:
    (DATA_DIR / folder).mkdir(exist_ok=True)
STATIC_DIR.mkdir(exist_ok=True)
HISTORY_DIR.mkdir(exist_ok=True)


def _resolve_file_path(file_type, filename):
    """Resuelve la ruta de un archivo plano en la estructura por planta.

    Prueba primero en data/planta_{code}/{ext}/ y hace fallback a
    data/{ext}/ (estructura plana legacy). Devuelve None si no existe.
    """
    planta_code = extract_planta_code(filename)
    path = DATA_DIR / planta_dirname(planta_code) / file_type / filename
    if path.exists():
        return path
    path = DATA_DIR / file_type / filename
    if path.exists():
        return path
    return None


def _planta_code_for(ext, name, path=None):
    """Devuelve el código de planta (3 dígitos) para archivar un archivo plano.

    - det: se lee PRIMARIAMENTE del nombre PPPSSSSS.DET (PPP = últimos 3 dígitos de la planta);
      si el nombre no tiene el formato, se lee del HEADER.
    - txt: se detecta el contenido; si es DET usa el header, si no el nombre.
    - resto: se usa el nombre del archivo.

    Requiere `path` (archivo en disco) para det/txt; si no, cae al nombre.
    """
    if ext == 'det' and path is not None:
        try:
            return extract_det_planta_code(str(path))
        except Exception:
            return extract_planta_code(name)
    if ext == 'txt' and path is not None:
        try:
            ctype = detect_content_type(read_flat_file(str(path)), name)
            if ctype == 'det':
                return extract_det_planta_code(str(path))
        except Exception:
            pass
    return extract_planta_code(name)


def transform_txt_file(txt_file, original_name: str):
    """Intenta convertir un archivo .txt a su tipo nativo (DES/INS/REP/INT/DET).

    Lee el contenido, detecta el tipo con huellas de nombre+contenido y
    renueva el archivo a data/planta_{code}/{tipo}/NOMBRE.TIPO.
    
    El original_name puede incluir ruta (webkitRelativePath). Se extrae el 
    basename para la conversión del nombre y la detección del código de planta.

    Devuelve dict {type, new_name, planta, path} si se transformó,
    o None si el tipo no se pudo determinar (queda como .txt).
    """
    import re as _re
    # Extraer solo el nombre del archivo (sin ruta) para la conversión
    # El frontend puede enviar webkitRelativePath con / como separador
    basename = original_name.split('/')[-1] if '/' in original_name else original_name
    
    try:
        content = read_flat_file(str(txt_file))
        # detect_flat_type puede usar el token del nombre si existe (ej: archivo.DES.txt)
        ttype = detect_flat_type(content, basename)
    except Exception:
        return None
    if not ttype:
        return None
    new_name = txt_to_native_name(basename, ttype)
    planta_code = extract_planta_code(new_name)
    dest = DATA_DIR / planta_dirname(planta_code) / ttype / new_name
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        # Ya existe el archivo nativo: no lo pisan, el .txt se queda
        return None
    shutil.move(str(txt_file), str(dest))  # copy+delete si cambia de dispositivo
    update_file_meta(dest, 'nuevo')
    # Quitar metadatos del .txt original si existían
    old_meta = META_DIR / f'{Path(txt_file).name}.json'
    if old_meta.exists():
        old_meta.unlink()
    return {'type': ttype, 'new_name': new_name, 'planta': planta_code, 'path': str(dest)}


def transform_existing_txts() -> int:
    """Convierte los .txt ya almacenados (estructura por planta y legacy) a su tipo nativo.

    Idempotente: los .txt que ya se transformaron desaparecen de los
    directorios txt/ y no se procesan dos veces. Devuelve cuántos se convirtieron.
    """
    count = 0
    targets = [d for d in DATA_DIR.glob('planta_*/txt') if d.is_dir()]
    flat = DATA_DIR / 'txt'
    if flat.is_dir():
        targets.append(flat)
    for d in targets:
        for f in sorted(d.iterdir()):
            if f.is_file() and f.name.lower().endswith('.txt'):
                if transform_txt_file(f, f.name):
                    count += 1
    return count


def migrate_to_plant_structure():
    """Migra archivos planos de data/{ext}/ a data/planta_{code}/{ext}/.

    Devuelve la cantidad de archivos movidos.
    """
    moved = 0
    for ext in ['des', 'rep', 'ins', 'int', 'det', 'txt']:
        ext_dir = DATA_DIR / ext
        if not ext_dir.exists():
            continue
        for f in sorted(ext_dir.iterdir()):
            if not f.is_file():
                continue
            planta_code = _planta_code_for(ext, f.name, str(f))
            dest_dir = DATA_DIR / planta_dirname(planta_code) / ext
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / f.name
            if not dest.exists():
                shutil.move(str(f), str(dest))
                moved += 1
    return moved


def list_plant_dirs():
    """Devuelve un dict {planta_code: set(exts)} de las plantas con archivos."""
    plants = {}
    for pd in sorted(DATA_DIR.glob('planta_*')):
        if not pd.is_dir():
            continue
        code = extract_planta_code(pd.name.replace('planta_', ''))
        exts = set()
        for ext in ['des', 'rep', 'ins', 'int', 'det', 'txt']:
            if (pd / ext).is_dir():
                exts.add(ext)
        if exts:
            plants[code] = exts
    return plants

# Funciones para gestión de metadatos
def get_file_meta(filepath):
    """Obtiene los metadatos de un archivo"""
    meta_file = META_DIR / f'{filepath.name}.json'
    if meta_file.exists():
        with open(meta_file, 'r') as f:
            return json.load(f)
    return {
        'status': 'nuevo',  # 'nuevo', 'visto', 'error'
        'uploaded_at': datetime.now().isoformat(),
        'last_opened': None
    }

def update_file_meta(filepath, status=None):
    """Actualiza los metadatos de un archivo"""
    meta_file = META_DIR / f'{filepath.name}.json'
    meta = get_file_meta(filepath)
    if status:
        meta['status'] = status
    meta['last_opened'] = datetime.now().isoformat()
    with open(meta_file, 'w') as f:
        json.dump(meta, f, indent=2)
    return meta


# === Historial de consultas ===

def load_verify_history():
    """Carga el historial de consultas de verificación"""
    if HISTORY_FILE.exists():
        try:
            with open(HISTORY_FILE, 'r') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            pass
    return {'entries': [], 'lastUpdated': None}


def save_verify_history(history):
    """Guarda el historial de consultas de verificación"""
    history['lastUpdated'] = datetime.now().isoformat()
    with open(HISTORY_FILE, 'w') as f:
        json.dump(history, f, indent=2)


def add_to_verify_history(planta_code, totals, errors):
    """Agrega una entrada al historial cuando se usa el modal de verificación"""
    history = load_verify_history()
    
    entry = {
        'id': f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{planta_code}",
        'timestamp': datetime.now().isoformat(),
        'planta': planta_code,
        'totals': totals or {},
        'errors': errors or [],
        'hasErrors': bool(errors and len(errors) > 0)
    }
    
    # Agregar al inicio (más reciente primero)
    history['entries'].insert(0, entry)
    
    # Mantener solo las últimas 100 entradas
    if len(history['entries']) > 100:
        history['entries'] = history['entries'][:100]
    
    save_verify_history(history)
    return entry


def get_verify_history(limit=50):
    """Obtiene las últimas N entradas del historial"""
    history = load_verify_history()
    return {
        'entries': history['entries'][:limit],
        'total': len(history['entries']),
        'lastUpdated': history.get('lastUpdated')
    }


def clear_verify_history():
    """Borra el historial de consultas"""
    if HISTORY_FILE.exists():
        HISTORY_FILE.unlink()
    return {'success': True, 'message': 'Historial borrado'}


# === Almacenamiento persistente de inspecciones ===

INSPECCIONES_FILE = BASE_DIR / '.data' / 'inspecciones.json'

def load_inspecciones():
    """Carga las inspecciones desde el archivo JSON persistente"""
    if INSPECCIONES_FILE.exists():
        try:
            with open(INSPECCIONES_FILE, 'r') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            pass
    return {'version': '1.0.0', 'inspecciones': [], 'metas': {}}


def save_inspecciones(data):
    """Guarda las inspecciones en el archivo JSON persistente"""
    data['metas']['ultima_actualizacion'] = datetime.now().isoformat()
    INSPECCIONES_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(INSPECCIONES_FILE, 'w') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def add_inspeccion(inspeccion_data):
    """Agrega una nueva inspección al almacenamiento persistente"""
    data = load_inspecciones()
    
    entry = {
        'id': f"ins_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
        'sif': inspeccion_data.get('sif', ''),
        'planta': inspeccion_data.get('planta', ''),
        'folio_pallet': inspeccion_data.get('folio_pallet', ''),
        'cajas': inspeccion_data.get('cajas', 0),
        'mercado': inspeccion_data.get('mercado', ''),
        'especie': inspeccion_data.get('especie', ''),
        'fecha_tentativa': inspeccion_data.get('fecha_tentativa', ''),
        'fecha_carga': datetime.now().isoformat(),
        'archivo': inspeccion_data.get('archivo', '')
    }
    
    if 'inspecciones' not in data:
        data['inspecciones'] = []
    data['inspecciones'].append(entry)
    
    # Actualizar metadatos
    if 'metas' not in data:
        data['metas'] = {}
    data['metas']['total_cargadas'] = data['metas'].get('total_cargadas', 0) + 1
    
    save_inspecciones(data)
    return entry


def get_inspecciones(limit=100):
    """Obtiene las últimas N inspecciones"""
    data = load_inspecciones()
    return {
        'inspecciones': data.get('inspecciones', [])[-limit:],
        'total': len(data.get('inspecciones', [])),
        'metas': data.get('metas', {})
    }


def clear_inspecciones():
    """Borra todas las inspecciones del almacenamiento persistente"""
    if INSPECCIONES_FILE.exists():
        INSPECCIONES_FILE.unlink()
    return {'success': True, 'message': 'Inspecciones borradas'}


def list_files_with_meta():
    """Lista los archivos con sus estados, organizados por planta y tipo."""
    files = {'des': [], 'rep': [], 'ins': [], 'int': [], 'det': [], 'txt': []}
    # Estructura nueva: data/planta_{code}/{ext}/
    for plant_dir in sorted(DATA_DIR.glob('planta_*')):
        if not plant_dir.is_dir():
            continue
        planta_code = extract_planta_code(plant_dir.name.replace('planta_', ''))
        for ext in ['des', 'rep', 'ins', 'int', 'det', 'txt']:
            ext_dir = plant_dir / ext
            if not ext_dir.is_dir():
                continue
            for f in sorted(ext_dir.glob('*')):
                if f.suffix.lower() == f'.{ext}':
                    meta = get_file_meta(f)
                    files[ext].append({
                        'name': f.name,
                        'path': str(f.relative_to(BASE_DIR)).replace(os.sep, '/'),
                        'planta': planta_code,
                        'size': f.stat().st_size,
                        'uploaded_at': meta.get('uploaded_at', ''),
                        'status': meta.get('status', 'nuevo'),
                        'last_opened': meta.get('last_opened')
                    })
    # Fallback: estructura plana legacy (data/{ext}/)
    for ext in ['des', 'rep', 'ins', 'int', 'det', 'txt']:
        old_dir = DATA_DIR / ext
        if not old_dir.exists():
            continue
        for f in sorted(old_dir.glob('*')):
            if f.suffix.lower() == f'.{ext}':
                meta = get_file_meta(f)
                files[ext].append({
                    'name': f.name,
                    'path': str(f.relative_to(BASE_DIR)).replace(os.sep, '/'),
                    'planta': extract_planta_code(f.name),
                    'size': f.stat().st_size,
                    'uploaded_at': meta.get('uploaded_at', ''),
                    'status': meta.get('status', 'nuevo'),
                    'last_opened': meta.get('last_opened')
                })
    for ext in files:
        files[ext].sort(key=lambda x: (0 if x['status'] == 'nuevo' else 1, x.get('planta', ''), x['name']))
    return files

# Datos de configuración del sistema SVD
SAG_CONFIG = {
    'ministry': 'Servicio Agrícola y Ganadero (SAG)',
    'program': 'Programa Origen',
    'country': 'Chile',
    'authority': 'Certificación Fitosanitaria de Productos Agrícolas de Exportación',
    'date': datetime.now().strftime('%d/%m/%Y')
}

# Estado de la comprobación de actualización (lo llena el hilo en background)
UPDATE_STATUS = {'checked': False, 'result': None}

# Cache para resultados de verificación (evita recalcular al generar PDF)
# Con la caché incremental de parseo (parsers/parse_cache.py), un rebuild
# solo re-lee los archivos que cambiaron; 60 s evita re-ejecutarlo por
# cada clic en "Verificar" sin que haya subido/quitado nada.
VERIFY_CACHE = {
    'data': None,
    'timestamp': 0,
    'ttl': 60  # 60 segundos de TTL (antes 2 s)
}


def _invalidate_verify_result():
    """Fuerza el próximo build de verificación (tras subir/borrar archivos)."""
    VERIFY_CACHE['data'] = None
    VERIFY_CACHE['timestamp'] = 0


@app.route('/api/update')
def api_update():
    """Devuelve el estado de la comprobación de actualización.

    El resultado se llena en background al iniciar el ejecutable. Si aún no
    está disponible, la interfaz puede reintentar.
    """
    result = UPDATE_STATUS.get('result')
    if not UPDATE_STATUS.get('checked') or result is None:
        # Aún no se completó la comprobación en background
        return jsonify({'update_available': False, 'pending': True}), 200
    return jsonify(result), 200


@app.route('/')
def index():
    """Página principal"""
    return render_template('index.html', config=SAG_CONFIG)


@app.route('/favicon.ico')
def favicon():
    """Favicon de la aplicación"""
    from flask import send_from_directory
    return send_from_directory(app.static_folder, 'favicon.ico', mimetype='image/x-icon')


@app.route('/api/status')
def api_status():
    """Estado de la API"""
    return jsonify({
        'status': 'online',
        'version': '1.0.0',
        'timestamp': datetime.now().isoformat(),
        'config': SAG_CONFIG
    })


@app.route('/api/turso/status')
def api_turso_status():
    """Diagnóstico de la conexión Turso REST (no expone el token)."""
    return jsonify(turso.status())


# Rutas para archivos planos

@app.route('/api/des/<path:filename>')
def read_des_file(filename):
    """Lee un archivo DES"""
    filename = filename.replace('\\', '/')
    filepath = BASE_DIR / filename
    
    if not filepath.exists():
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    try:
        des = parse_des_file(str(filepath))
        # Marcar como visto
        meta = update_file_meta(filepath, 'visto')
        data = des.to_dict()
        data['status'] = meta.get('status', 'visto')
        return jsonify({
            'filename': filename,
            'data': data
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/rep/<path:filename>')
def read_rep_file(filename):
    """Lee un archivo REP"""
    filename = filename.replace('\\', '/')
    filepath = BASE_DIR / filename
    
    if not filepath.exists():
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    try:
        rep = parse_rep_file(str(filepath))
        # Marcar como visto
        meta = update_file_meta(filepath, 'visto')
        data = rep.to_dict()
        data['status'] = meta.get('status', 'visto')
        return jsonify({
            'filename': filename,
            'data': data
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/ins/<path:filename>')
def read_ins_file(filename):
    """Lee un archivo INS"""
    filename = filename.replace('\\', '/')
    filepath = BASE_DIR / filename
    
    if not filepath.exists():
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    try:
        ins = parse_ins_file(str(filepath))
        # Marcar como visto
        meta = update_file_meta(filepath, 'visto')
        data = ins.to_dict()
        data['status'] = meta.get('status', 'visto')
        return jsonify({
            'filename': filename,
            'data': data
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/int/<path:filename>')
def read_int_file(filename):
    """Lee un archivo INT (Despacho Interplanta)"""
    filename = filename.replace('\\', '/')
    filepath = BASE_DIR / filename
    
    if not filepath.exists():
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    try:
        int_val = parse_int_file(str(filepath))
        # Marcar como visto
        meta = update_file_meta(filepath, 'visto')
        data = int_val.to_dict()
        data['status'] = meta.get('status', 'visto')
        return jsonify({
            'filename': filename,
            'data': data
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/det/<path:filename>')
def read_det_file(filename):
    """Lee un archivo DET (Anulaciones)"""
    filename = filename.replace('\\', '/')
    filepath = BASE_DIR / filename
    
    if not filepath.exists():
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    try:
        det = parse_det_file(str(filepath))
        # Marcar como visto
        meta = update_file_meta(filepath, 'visto')
        data = det.to_dict()
        data['status'] = meta.get('status', 'visto')
        return jsonify({
            'filename': filename,
            'data': data
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/txt/<path:filename>')
def read_txt_file(filename):
    """Lee un archivo TXT (puede contener datos de cualquier tipo)"""
    filename = filename.replace('\\', '/')
    filepath = BASE_DIR / filename
    
    if not filepath.exists():
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    try:
        # Intentar leer como texto plano
        with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
            content = f.read(10000)  # Limitar contenido para respuesta
        # Marcar como visto
        meta = update_file_meta(filepath, 'visto')
        return jsonify({
            'filename': filename,
            'content': content[:5000],
            'status': meta.get('status', 'visto')
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# Rutas para base de datos

@app.route('/api/database/metadata')
def database_metadata():
    """Metadatos de la base de datos"""
    mdb_path = BASE_DIR / '.data' / 'sagmod.mdb'
    
    if not mdb_path.exists():
        return jsonify({'error': 'Base de datos no encontrada en ' + str(mdb_path)}), 404
    
    try:
        summary = get_database_summary(str(mdb_path))
        return jsonify(summary)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/database/table/<table_name>')
def database_table(table_name):
    """Obtiene los registros de una tabla"""
    mdb_path = BASE_DIR / '.data' / 'sagmod.mdb'
    
    if not mdb_path.exists():
        return jsonify({'error': 'Base de datos no encontrada'}), 404
    
    try:
        mdb = MDBParser(str(mdb_path))
        table = mdb.get_table(table_name)
        return jsonify({
            'table': table_name,
            'records': table.records
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# === Datos de referencia (plantas / especies / países-mercados) ===
# Fuente primaria: Turso. db/*.json queda como respaldo local y mirror.
# Esta sección permite administrarlos por GUI: añadir, editar, eliminar,
# backup/restore e import/export. Tras cada escritura se invalida la caché.

REF_DB_DIR = BASE_DIR / 'db'
REF_BACKUP_DIR = REF_DB_DIR / 'backups'
REF_MAX_BACKUPS = 5

REF_CATEGORIES = {
    'plantas':  {'file': 'plantas.json',  'code': 'codigo_planta',  'name': 'nombre_planta'},
    'especies': {'file': 'especies.json', 'code': 'codigo_especie', 'name': 'nombre_especie'},
    'paises':   {'file': 'paises.json',   'code': 'cod_pais',       'name': 'nombre_pais'},
}


def _ref_path(col):
    return REF_DB_DIR / REF_CATEGORIES[col]['file']


def _ref_load(col):
    """Lee desde Turso; cae al JSON local si Turso no está disponible."""
    if col not in REF_CATEGORIES:
        return []
    return ref_data.load(col)


def _ref_save(col, data):
    """Escribe en Turso y actualiza el mirror JSON local."""
    return ref_data.save_all(col, data)


def _ref_backup(col):
    """Copia el archivo actual a db/backups/ (conserva los últimos REF_MAX_BACKUPS)."""
    p = _ref_path(col)
    if not p.exists():
        return
    REF_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    dst = REF_BACKUP_DIR / f'{col}_{stamp}.json'
    shutil.copy2(p, dst)
    for old in sorted(REF_BACKUP_DIR.glob(f'{col}_*.json'))[:-REF_MAX_BACKUPS]:
        old.unlink(missing_ok=True)


def _ref_find_dup(col, data, codigo, condicion='', idx=-1):
    """Devuelve el índice del registro duplicado o -1.

    Plantas/países: el código es único. Especies: (código + condición) es
    la clave, porque el mismo código puede existir con condiciones distintas
    (fresco / procesado).
    """
    spec = REF_CATEGORIES[col]
    for i, item in enumerate(data):
        if i == idx:
            continue
        if str(item.get(spec['code'], '') or '').strip() != codigo:
            continue
        if col == 'especies' and str(item.get('condicion_especie', '') or '').strip() != condicion:
            continue
        return i
    return -1


def _ref_validate(codigo, nombre):
    codigo = str(codigo or '').strip()
    nombre = str(nombre or '').strip()
    if not codigo:
        return None, 'El código es obligatorio'
    if not nombre:
        return None, 'El nombre es obligatorio'
    return codigo, None


@app.route('/configuracion')
def configuracion_page():
    """Página de administración de datos de referencia."""
    return render_template('configuracion.html')



@app.route('/perfil')
def perfil_page():
    if 'user_id' not in session:
        flash('Por favor inicia sesión para acceder a tu perfil.')
        return redirect(url_for('login'))
    from db import get_user_by_id, log_action
    user = get_user_by_id(session['user_id'])
    # Contar logs del usuario
    from db import _get_conn
    conn = _get_conn()
    cur = conn.execute(
        "SELECT COUNT(*) FROM audit_logs WHERE user_id = ?",
        (user['id'],)
    )
    log_count = cur.fetchone()[0]
    conn.close()
    return render_template('perfil.html', title='Mi Perfil', user=user, log_count=log_count)
@app.route('/api/ref')
def ref_list():
    """Devuelve las listas completas de plantas, especies y países."""
    return jsonify({col: _ref_load(col) for col in REF_CATEGORIES})


@app.route('/api/ref/backups')
def ref_backups():
    """Lista de backups disponibles por columna."""
    REF_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    return jsonify({
        col: [p.name for p in sorted(REF_BACKUP_DIR.glob(f'{col}_*.json'))[-REF_MAX_BACKUPS:]]
        for col in REF_CATEGORIES
    })


@app.route('/api/ref/restore', methods=['POST'])
def ref_restore():
    """Restaura el backup más reciente de una columna."""
    body = request.get_json(silent=True) or {}
    col = body.get('columna')
    if col not in REF_CATEGORIES:
        return jsonify({'error': 'Columna inválida. Use "plantas", "especies" o "paises".'}), 400
    REF_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backups = sorted(REF_BACKUP_DIR.glob(f'{col}_*.json'))
    if not backups:
        return jsonify({'error': f'No hay backup para {col}'}), 404
    latest = backups[-1]
    with open(latest, 'r', encoding='utf-8') as f:
        data = json.load(f)
    _ref_backup(col)  # el estado actual también queda respaldado
    saved_cloud = _ref_save(col, data)
    reload_ref_data()
    return jsonify({'ok': True, 'columna': col, 'restaurado': latest.name, 'items': len(data), 'cloud': saved_cloud})


@app.route('/api/ref/<col>', methods=['POST'])
def ref_add(col):
    """Añade un registro (código + nombre, +condición en especies)."""
    if col not in REF_CATEGORIES:
        return jsonify({'error': 'Categoría inválida'}), 400
    spec = REF_CATEGORIES[col]
    body = request.get_json(silent=True) or {}
    codigo, err = _ref_validate(body.get('codigo'), body.get('nombre'))
    if err:
        return jsonify({'error': err}), 400
    condicion = str(body.get('condicion', '') or '').strip()
    data = _ref_load(col)
    if _ref_find_dup(col, data, codigo, condicion) != -1:
        msg = f'Ya existe el código {codigo}'
        if col == 'especies' and condicion:
            msg += f' con condición "{condicion}"'
        return jsonify({'error': msg}), 409
    item = {spec['code']: codigo, spec['name']: str(body.get('nombre', '')).strip()}
    if col == 'especies':
        item['condicion_especie'] = condicion
    _ref_backup(col)
    saved_cloud = ref_data.add_item(col, codigo, item[spec['name']], condicion)
    reload_ref_data()
    data = _ref_load(col)
    return jsonify({'ok': True, 'columna': col, 'items': len(data), 'cloud': saved_cloud})


@app.route('/api/ref/<col>/<int:idx>', methods=['PUT'])
def ref_update(col, idx):
    """Edita el registro en idx (código y nombre; en especies la condición se conserva)."""
    if col not in REF_CATEGORIES:
        return jsonify({'error': 'Categoría inválida'}), 400
    spec = REF_CATEGORIES[col]
    body = request.get_json(silent=True) or {}
    codigo, err = _ref_validate(body.get('codigo'), body.get('nombre'))
    if err:
        return jsonify({'error': err}), 400
    data = _ref_load(col)
    if idx >= len(data):
        return jsonify({'error': 'Índice fuera de rango; recargue la lista y vuelva a intentarlo'}), 400
    item = data[idx]
    condicion = str(item.get('condicion_especie', '') or '') if col == 'especies' else ''
    if _ref_find_dup(col, data, codigo, condicion, idx=idx) != -1:
        return jsonify({'error': f'Ya existe el código {codigo} en otro registro de esta lista'}), 409
    item[spec['code']] = codigo
    item[spec['name']] = str(body.get('nombre', '')).strip()
    _ref_backup(col)
    saved_cloud = ref_data.update_item(col, idx, codigo, item[spec['name']], condicion)
    reload_ref_data()
    data = _ref_load(col)
    return jsonify({'ok': True, 'columna': col, 'items': len(data), 'cloud': saved_cloud})


@app.route('/api/ref/<col>/<int:idx>', methods=['DELETE'])
def ref_delete(col, idx):
    """Elimina el registro en idx."""
    if col not in REF_CATEGORIES:
        return jsonify({'error': 'Categoría inválida'}), 400
    data = _ref_load(col)
    if idx >= len(data):
        return jsonify({'error': 'Índice fuera de rango; recargue la lista y vuelva a intentarlo'}), 400
    removed = data.pop(idx)
    _ref_backup(col)
    saved_cloud = ref_data.delete_item(col, idx)
    reload_ref_data()
    data = _ref_load(col)
    return jsonify({'ok': True, 'columna': col, 'eliminado': removed, 'items': len(data), 'cloud': saved_cloud})


@app.route('/api/ref/<col>/download')
def ref_download(col):
    """Descarga el JSON actual de la columna."""
    if col not in REF_CATEGORIES:
        return jsonify({'error': 'Categoría inválida'}), 400
    p = _ref_path(col)
    if not p.exists():
        return jsonify({'error': 'El archivo no existe'}), 404
    return send_file(str(p), as_attachment=True, download_name=REF_CATEGORIES[col]['file'])


@app.route('/api/ref/<col>/import', methods=['POST'])
def ref_import(col):
    """Reemplaza la lista completa de la columna con un JSON subido."""
    if col not in REF_CATEGORIES:
        return jsonify({'error': 'Categoría inválida'}), 400
    spec = REF_CATEGORIES[col]
    f = request.files.get('archivo')
    if f is None:
        return jsonify({'error': 'Falta el archivo (campo "archivo")'}), 400
    try:
        data = json.loads(f.read().decode('utf-8'))
    except Exception:
        return jsonify({'error': 'El archivo no es un JSON válido'}), 400
    if not isinstance(data, list) or not all(isinstance(i, dict) for i in data):
        return jsonify({'error': 'El JSON debe ser una lista de objetos con código y nombre'}), 400
    clean = []
    for i in data:
        codigo = str(i.get(spec['code'], '') or '').strip()
        nombre = str(i.get(spec['name'], '') or '').strip()
        if not codigo or not nombre:
            return jsonify({'error': 'Hay registros sin código o sin nombre; corrígalos antes de importar'}), 400
        item = {spec['code']: codigo, spec['name']: nombre}
        if col == 'especies':
            item['condicion_especie'] = str(i.get('condicion_especie', '') or '').strip()
        clean.append(item)
    _ref_backup(col)
    saved_cloud = _ref_save(col, clean)
    reload_ref_data()
    return jsonify({'ok': True, 'columna': col, 'items': len(clean), 'cloud': saved_cloud})


# Rutas para videos

@app.route('/api/videos')
def list_videos():
    """Lista los videos disponibles"""
    videos = []
    
    # Buscar en varios directorios
    video_dirs = [
        STATIC_DIR / 'videos',
        Path('/home/vichop/Descargas/InstaladorSVD/Instalador SVD')
    ]
    
    for vdir in video_dirs:
        if vdir.exists():
            for f in vdir.glob('*.avi'):
                videos.append({
                    'filename': f.name,
                    'path': str(f),
                    'size': f.stat().st_size
                })
    
    return jsonify({'videos': videos})


@app.route('/api/video/<path:filename>')
def stream_video(filename):
    """Streaming de video"""
    video_path = BASE_DIR / filename
    
    # Buscar también en el directorio del instalador
    if not video_path.exists():
        search_paths = [
            Path('/home/vichop/Descargas/InstaladorSVD/Instalador SVD') / filename
        ]
        for sp in search_paths:
            if sp.exists():
                video_path = sp
                break
    
    if not video_path.exists():
        return jsonify({'error': 'Video no encontrado'}), 404
    
    return send_file(video_path, mimetype='video/x-msvideo')


# Rutas para archivos planos y organización

@app.route('/api/organize', methods=['POST'])
def organize_files():
    """Mueve archivos desde /imports a la estructura por planta data/planta_{code}/{ext}/"""
    count = 0
    if IMPORT_DIR.exists():
        for f in IMPORT_DIR.iterdir():
            if f.is_file():
                ext = f.suffix.lower().replace('.', '')
                if ext in ['des', 'rep', 'ins', 'int', 'det', 'txt']:
                    planta_code = _planta_code_for(ext, f.name, str(f))
                    dest = DATA_DIR / planta_dirname(planta_code) / ext / f.name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(f), str(dest))
                    update_file_meta(dest, 'nuevo')
                    count += 1
                    # Si es .txt, intentar convertirlo a su tipo nativo
                    if ext == 'txt':
                        transform_txt_file(dest, f.name)
    _invalidate_verify_result()
    return jsonify({'message': f'Organizados {count} archivos'})


@app.route('/api/upload', methods=['POST'])
def upload_file():
    """Sube un archivo y lo organiza en la estructura por planta"""
    if 'file' not in request.files:
        return jsonify({'error': 'No file'}), 400
    file = request.files['file']
    filename = secure_filename(file.filename)
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    
    if ext not in ['des', 'rep', 'ins', 'int', 'det', 'txt']:
        return jsonify({'error': 'Formato no soportado'}), 400

    if ext in ('det', 'txt'):
        # La planta sale del header del archivo, no del nombre: se guarda en
        # temporal, se resuelve la planta y se mueve a su lugar.
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False, suffix=f'.{ext}') as _tf:
            _tmp = _tf.name
        file.save(_tmp)
        transformed = transform_txt_file(_tmp, filename) if ext == 'txt' else None
        if transformed:
            # El .txt se convirtió a su tipo nativo (p. ej. 10100014.REP)
            planta_code = transformed['planta']
            dest = Path(transformed['path'])
        else:
            planta_code = _planta_code_for(ext, filename, _tmp)
            dest = DATA_DIR / planta_dirname(planta_code) / ext / filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(_tmp, str(dest))
        update_file_meta(dest, 'nuevo')
        resp = {'message': 'Archivo subido y organizado', 'filename': filename,
                'status': 'nuevo', 'planta': planta_code}
        if transformed:
            resp.update({'transformed': True,
                         'transformed_as': transformed['type'].upper(),
                         'new_filename': transformed['new_name']})
        _invalidate_verify_result()
        return jsonify(resp)
    else:
        planta_code = extract_planta_code(filename)
        dest = DATA_DIR / planta_dirname(planta_code) / ext / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        file.save(str(dest))
    update_file_meta(dest, 'nuevo')
    _invalidate_verify_result()
    return jsonify({'message': 'Archivo subido y organizado', 'filename': filename, 'status': 'nuevo', 'planta': planta_code})


def _extract_planta_from_path(filename: str) -> str:
    """Extrae el código de planta de un nombre de archivo que puede contener subcarpetas.
    
    Ejemplos:
        '10100014.REP' -> '101'
        'subcarpeta/10100014.REP' -> '101'  (ruta normalizada con /)
    
    Args:
        filename: Nombre del archivo, puede incluir ruta relativa del frontend
        
    Returns:
        Código de planta de 3 dígitos o '000' si no se puede determinar
    """
    import re as _re
    # Primero extraer el nombre del archivo base (sin carpetas)
    # El frontend envía webkitRelativePath con / como separador
    basename = filename.split('/')[-1] if '/' in filename else filename
    clean_name = basename.replace(' ', '')
    match = PLANTA_FILE_RE.match(clean_name)
    if match:
        return match.group(1)
    # Fallback: los 3 primeros dígitos si son numéricos
    first3 = clean_name[:3]
    return first3 if first3.isdigit() else '000'


# Extensiones consideradas como comprimidos (constante global para reutilizar)
COMPRESSED_EXTS = {'zip', 'rar', '7z', 'tar', 'gz', 'bz2', 'xz', 'exe', 'bin'}
SUPPORTED_EXTS = {'des', 'rep', 'ins', 'int', 'det', 'txt'}

# Comprimidos que el servidor extrae (y recurre si dentro hay otro).
EXTRACTABLE_EXTS = {'zip', 'tar', 'gz', 'rar', '7z'}
# El resto de COMPRESSED_EXTS (ejecutables y formatos sin soporte) se rechaza.
#
# Límites de seguridad para la extracción (protección anti zip-bomb).
MAX_EXTRACT_DEPTH = 5
MAX_EXTRACT_TOTAL_BYTES = 500 * 1024 * 1024
MAX_EXTRACT_TOTAL_FILES = 10_000


def _get_basename(filename: str) -> str:
    """Extrae el nombre del archivo base de una ruta (maneja webkitRelativePath)."""
    return filename.split('/')[-1] if '/' in filename else filename


def _get_extension(filename: str) -> str:
    """Obtiene la extensión de un archivo en minúsculas."""
    return filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''


def _process_native_file(file, basename: str, ext: str, planta_code: str, uploaded: list):
    """Procesa archivos nativos (DES, REP, INS, INT) y los guarda en su carpeta."""
    filename = secure_filename(basename)
    dest = DATA_DIR / planta_dirname(planta_code) / ext / filename
    dest.parent.mkdir(parents=True, exist_ok=True)
    
    if not dest.exists():
        file.save(str(dest))
        update_file_meta(dest, 'nuevo')
        uploaded.append({'filename': basename, 'type': ext, 'status': 'nuevo', 'planta': planta_code})
    else:
        uploaded.append({'filename': basename, 'type': ext, 'status': 'existent', 'planta': planta_code})


def _process_det_txt_file(file, basename: str, ext: str, planta_code: str, uploaded: list, errors: list):
    """Procesa archivos DET o TXT (puede transformarse)."""
    import tempfile
    
    with tempfile.NamedTemporaryFile(delete=False, suffix=f'.{ext}') as _tf:
        _tmp = _tf.name
    file.save(_tmp)
    
    # Intentar transformar si es .txt
    if ext == 'txt':
        transformed = transform_txt_file(_tmp, basename)
    else:
        transformed = None
    
    if transformed:
        # El archivo se transformó y ya fue movido a su destino nativo
        uploaded.append({
            'filename': transformed['new_name'],
            'type': transformed['type'],
            'status': 'nuevo',
            'planta': transformed['planta'],
            'transformed': True
        })
    else:
        # No se pudo transformar o es DET - guardar como det/txt
        dest = DATA_DIR / planta_dirname(planta_code) / ext / basename
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.move(_tmp, str(dest))
            update_file_meta(dest, 'nuevo')
            uploaded.append({'filename': basename, 'type': ext, 'status': 'nuevo', 'planta': planta_code})
        else:
            if os.path.exists(_tmp):
                os.unlink(_tmp)
            uploaded.append({'filename': basename, 'type': ext, 'status': 'existent', 'planta': planta_code})


# ─── Extracción de comprimidos (recursiva) ─────────────────────────────────
#
# Cuando una carga de carpeta incluye un .zip/.tar/.gz/.rar/.7z conocido,
# el servidor lo extrae y procesa los archivos planos que contiene
# (.des/.rep/.ins/.int/.det/.txt). Si el contenido incluye otro comprimido,
# se extrae a su vez (BFS) hasta MAX_EXTRACT_DEPTH niveles.
#
# Medidas de seguridad:
#   - Zip-slip: los nombres de miembros se sanean (basename + secure_filename)
#     y se verifica que el destino quede dentro del directorio de extracción.
#   - Zip-bomb: topes de bytes y cantidad de archivos por solicitud.
#   - Ejecutables (.exe, .bin) y contenido extraño NUNCA se extraen:
#     se rechazan con motivo explícito.

class _ExtractionError(Exception):
    """Error de extracción con un mensaje apto para mostrar al usuario."""


class _DiskFile:
    """Archivo en disco que se comporta como FileStorage (con .save)
    para reutilizar los helpers de procesamiento nativo/det-txt."""

    def __init__(self, path: Path, name: str):
        self._path = Path(path)
        self.filename = name

    def save(self, dest, **kwargs):
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(str(self._path), str(dest))


def _sanitize_member_name(name: str) -> str:
    """Devuelve el basename seguro de un miembro de un archivo comprimido
    (protección zip-slip: nada puede escapar del directorio de extracción)."""
    base = name.replace('\\', '/').split('/')[-1]
    return secure_filename(base)


def _extract_zip(archive: Path, dest_dir: Path) -> list:
    """Extrae un .zip miembro a miembro."""
    import zipfile
    files = []
    with zipfile.ZipFile(archive) as zf:
        root = dest_dir.resolve()
        for info in zf.infolist():
            if info.is_dir():
                continue
            member = _sanitize_member_name(info.filename)
            if not member:
                continue
            target = dest_dir / member
            try:
                target.resolve().relative_to(root)
            except ValueError:
                continue
            with zf.open(info) as src, open(target, 'wb') as out:
                shutil.copyfileobj(src, out)
            files.append(target)
    return files


def _extract_tar(archive: Path, dest_dir: Path) -> list:
    """Extrae .tar/.tar.gz/.tar.bz2/.tar.xz (la compresión se autodetecta)."""
    import tarfile
    files = []
    with tarfile.open(archive, 'r:*') as tf:
        root = dest_dir.resolve()
        for m in tf.getmembers():
            if not m.isfile():
                continue  # descarta directorios, enlaces simbólicos y dispositivos
            member = _sanitize_member_name(m.name)
            if not member:
                continue
            target = dest_dir / member
            try:
                target.resolve().relative_to(root)
            except ValueError:
                continue
            src = tf.extractfile(m)
            if src is None:
                continue
            with open(target, 'wb') as out:
                shutil.copyfileobj(src, out)
            files.append(target)
    return files


def _decompress_gz_single(archive: Path, dest_dir: Path, source_name: str) -> list:
    """Descomprime un .gz de archivo único y recupera la extensión original.
    '10300014.DES.gz' -> '10300014.DES'"""
    import gzip
    base = _sanitize_member_name(source_name)
    if base.lower().endswith('.gz'):
        base = base[:-3]
    if not base:
        raise _ExtractionError('nombre de archivo no válido')
    target = dest_dir / base
    with gzip.open(archive, 'rb') as src, open(target, 'wb') as out:
        shutil.copyfileobj(src, out)
    return [target]


try:
    import py7zr
except Exception:  # sin las C-extensions el módulo no importa; se usa el binario
    py7zr = None

try:
    import rarfile
except Exception:
    rarfile = None


def _extract_7z(archive: Path, dest_dir: Path) -> list:
    """Extrae un .7z con py7zr; si no está disponible, con el binario 7z."""
    if py7zr is not None:
        try:
            with py7zr.SevenZipFile(str(archive)) as ar:
                ar.extractall(path=str(dest_dir))
            return [p for p in dest_dir.rglob('*') if p.is_file()]
        except Exception as e:
            msg = str(e)
            if 'password' in msg.lower():
                raise _ExtractionError('protegido con contraseña; descomprímalo en su máquina antes de subirlo')
            # py7zr falló en este build: continuar con el binario de respaldo
    for tool in ('7zz', '7z'):
        path = shutil.which(tool)
        if not path:
            continue
        result = subprocess.run(
            [path, 'x', '-y', f'-o{dest_dir}', str(archive)],
            capture_output=True, text=True)
        if result.returncode <= 1:  # 1 = advertencia, pero la extracción salió
            return [p for p in dest_dir.rglob('*') if p.is_file()]
        raise _ExtractionError(f'no se pudo extraer con 7-Zip: {result.stderr.strip()[:200]}')
    raise _ExtractionError('sin herramienta disponible para extraer 7z en el servidor (py7zr o 7z)')


def _find_rar_tool() -> str:
    """Busca una herramienta del sistema que extraiga RAR (prioridad por soporte RAR5)."""
    for tool in ('unrar', 'bsdtar', 'unar', 'unrar-free'):
        if shutil.which(tool):
            return tool
    return None


def _extract_rar(archive: Path, dest_dir: Path) -> list:
    """Extrae un .rar con rarfile y la herramienta de sistema disponible."""
    if rarfile is None:
        raise _ExtractionError('la librería rarfile no está instalada en el servidor')
    tool = _find_rar_tool()
    if not tool:
        raise _ExtractionError('sin herramienta RAR disponible en el servidor; instale unrar, bsdtar o 7-Zip')
    try:
        rarfile.UNRAR_TOOL = tool
        with rarfile.RarFile(str(archive)) as rf:
            rf.extractall(str(dest_dir))
        return [p for p in dest_dir.rglob('*') if p.is_file()]
    except Exception as e:
        msg = str(e)
        if 'password' in msg.lower() or 'PASSWORD' in msg:
            raise _ExtractionError('protegido con contraseña; descomprímalo en su máquina antes de subirlo')
        raise _ExtractionError(f'no se pudo extraer el RAR ({tool}): {msg[:200]}')


def _extract_archive(archive: Path, ext: str, dest_dir: Path, source_name: str) -> list:
    """Extrae el comprimido `archive` (extensión `ext`) hacia `dest_dir`.

    Lanza _ExtractionError con un mensaje para el usuario si no puede.
    """
    ext = ext.lower()
    if ext == 'zip':
        import zipfile
        try:
            return _extract_zip(archive, dest_dir)
        except zipfile.BadZipFile:
            raise _ExtractionError('archivo corrupto o no es un ZIP válido')
        except RuntimeError:
            raise _ExtractionError('protegido con contraseña; descomprímalo en su máquina antes de subirlo')
    if ext in ('tar', 'gz'):
        import tarfile
        if tarfile.is_tarfile(archive):
            try:
                return _extract_tar(archive, dest_dir)
            except (tarfile.TarError, OSError, EOFError) as e:
                raise _ExtractionError(f'no es un TAR válido: {str(e)[:120]}')
        if ext == 'gz':
            try:
                return _decompress_gz_single(archive, dest_dir, source_name)
            except (OSError, EOFError):
                raise _ExtractionError('archivo corrupto o no es un GZ válido')
        raise _ExtractionError('archivo corrupto o no es un TAR válido')
    if ext == '7z':
        return _extract_7z(archive, dest_dir)
    if ext == 'rar':
        return _extract_rar(archive, dest_dir)
    raise _ExtractionError('formato de compresión no soportado')


class _ExtractContext:
    """Estado compartido de la extracción para una carga de carpeta."""

    def __init__(self, uploaded, errors, compressed_rejected, unsupported_rejected):
        self.uploaded = uploaded
        self.errors = errors
        self.compressed_rejected = compressed_rejected
        self.unsupported_rejected = unsupported_rejected
        self.temp_root = Path(tempfile.mkdtemp(prefix='svd_ext_'))
        self.extracted_count = 0     # archivos planos que salieron de los comprimidos
        self.archives_processed = 0  # comprimidos extraídos con éxito
        self.total_bytes = 0
        self.total_files = 0
        self._subdirs = 0

    def new_dest(self) -> Path:
        self._subdirs += 1
        d = self.temp_root / f'arc{self._subdirs}'
        d.mkdir()
        return d

    def budget_ok(self, size: int) -> bool:
        if self.total_files >= MAX_EXTRACT_TOTAL_FILES:
            return False
        if self.total_bytes + size > MAX_EXTRACT_TOTAL_BYTES:
            return False
        self.total_bytes += size
        self.total_files += 1
        return True

    def cleanup(self):
        shutil.rmtree(self.temp_root, ignore_errors=True)


def _process_extracted(files: list, origin: str, depth: int, ctx: _ExtractContext):
    """Procesa los archivos extraídos de un comprimido.

    BFS sobre comprimidos anidados: cada extraído se clasifica
    (soportado / extraíble / extra) y los anidados se extraen a su turno.
    """
    queue = deque(files)
    while queue:
        f = queue.popleft()
        ext = _get_extension(f.name)
        if ext in EXTRACTABLE_EXTS:
            if depth + 1 > MAX_EXTRACT_DEPTH:
                ctx.compressed_rejected.append({
                    'file': f'{origin}/{f.name}',
                    'error': f'comprimido anidado por encima del nivel {MAX_EXTRACT_DEPTH}'})
                continue
            if not ctx.budget_ok(f.stat().st_size):
                ctx.compressed_rejected.append({
                    'file': f'{origin}/{f.name}',
                    'error': 'límite de extracción alcanzado (tamaño o cantidad de archivos)'})
                continue
            try:
                nested = _extract_archive(f, ext, ctx.new_dest(), f.name)
            except _ExtractionError as e:
                ctx.compressed_rejected.append({'file': f'{origin}/{f.name}', 'error': str(e)})
                continue
            if not nested:
                ctx.errors.append({'file': f'{origin}/{f.name}', 'error': 'comprimido vacío'})
                continue
            ctx.archives_processed += 1
            queue.extend(nested)
        elif ext in SUPPORTED_EXTS:
            if not ctx.budget_ok(f.stat().st_size):
                ctx.unsupported_rejected.append({'file': f.name, 'error': 'límite de extracción alcanzado'})
                continue
            planta_code = _extract_planta_from_path(f.name)
            disk_file = _DiskFile(f, f.name)
            if ext in ('des', 'rep', 'ins', 'int'):
                _process_native_file(disk_file, f.name, ext, planta_code, ctx.uploaded)
            else:
                _process_det_txt_file(disk_file, f.name, ext, planta_code, ctx.uploaded, ctx.errors)
            ctx.extracted_count += 1
        else:
            ctx.unsupported_rejected.append({
                'file': f'{origin}/{f.name}',
                'error': 'contenido no soportado en el comprimido'})


def _process_uploaded_archive(file, basename: str, ext: str, ctx: _ExtractContext):
    """Extrae un comprimido subido y procesa su contenido (o rechaza con motivo)."""
    with tempfile.NamedTemporaryFile(delete=False, suffix=f'.{ext}') as tf:
        tmp = tf.name
    file.save(tmp)
    try:
        if not ctx.budget_ok(Path(tmp).stat().st_size):
            ctx.compressed_rejected.append({
                'file': secure_filename(basename),
                'error': 'límite de extracción alcanzado (tamaño o cantidad de archivos)'})
            return
        members = _extract_archive(Path(tmp), ext, ctx.new_dest(), basename)
    except _ExtractionError as e:
        ctx.compressed_rejected.append({'file': secure_filename(basename), 'error': str(e)})
        return
    finally:
        os.unlink(tmp)
    if not members:
        ctx.errors.append({'file': basename, 'error': 'comprimido vacío o sin contenido extraíble'})
        return
    ctx.archives_processed += 1
    _process_extracted(members, basename, depth=1, ctx=ctx)


@app.route('/api/upload/folder', methods=['POST'])
def upload_folder():
    """Sube una carpeta completa de archivos planos.
    
    Maneja archivos en subdirectorios (webkitRelativePath) y organiza
    los archivos en la estructura data/planta_{code}/{ext}/.
    
    Retorna información detallada sobre archivos procesados, rechazados
    y transformados.
    """
    if 'folder' not in request.files:
        return jsonify({'error': 'No folder provided'}), 400
    
    files = request.files.getlist('folder')
    uploaded = []
    errors = []
    compressed_rejected = []
    unsupported_rejected = []
    ctx = _ExtractContext(uploaded, errors, compressed_rejected, unsupported_rejected)

    try:
        for file in files:
            if file.filename == '':
                continue

            # Extraer el nombre y extensión del archivo
            basename = _get_basename(file.filename)
            ext = _get_extension(basename)

            # Comprimido conocido: extraer y procesar su contenido (recursivo)
            if ext in EXTRACTABLE_EXTS:
                _process_uploaded_archive(file, basename, ext, ctx)
                continue

            # Comprimidos que no se extraen: ejecutables y formatos sin soporte
            if ext in COMPRESSED_EXTS:
                reason = ('archivo ejecutable, nunca se extrae'
                          if ext in ('exe', 'bin')
                          else 'formato de compresión no extraíble por el servidor')
                compressed_rejected.append({'file': secure_filename(basename), 'error': reason})
                continue

            if ext not in SUPPORTED_EXTS:
                unsupported_rejected.append({
                    'file': secure_filename(basename),
                    'error': 'Formato no soportado'
                })
                continue

            # Extraer código de planta del nombre del archivo base
            planta_code = _extract_planta_from_path(basename)

            # Procesar según tipo de archivo
            if ext in ('des', 'rep', 'ins', 'int'):
                _process_native_file(file, basename, ext, planta_code, uploaded)
            elif ext in ('det', 'txt'):
                _process_det_txt_file(file, basename, ext, planta_code, uploaded, errors)
    finally:
        ctx.cleanup()

    _invalidate_verify_result()
    return jsonify({
        'uploaded': uploaded,
        'total': len(uploaded),
        'transformed_count': sum(1 for u in uploaded if u.get('transformed')),
        'errors': errors,
        'compressed_rejected': compressed_rejected,
        'unsupported_rejected': unsupported_rejected,
        'extracted_count': ctx.extracted_count,
        'extracted_archives': ctx.archives_processed
    })


@app.route('/api/files')
def list_files():
    """Lista los archivos planos organizados con su estado"""
    return jsonify(list_files_with_meta())


@app.route('/api/file/mark', methods=['POST'])
def mark_file():
    """Marca un archivo como visto o nuevo"""
    data = request.get_json()
    filepath = BASE_DIR / data['path']
    status = data.get('status', 'visto')
    
    if not filepath.exists():
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    meta = update_file_meta(filepath, status)
    return jsonify({'message': f'Archivo marcado como {status}', 'meta': meta})


@app.route('/api/file/delete', methods=['POST'])
def delete_file():
    """Elimina un archivo y sus metadatos"""
    data = request.get_json()
    filepath = BASE_DIR / data['path']
    
    if not filepath.exists():
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    try:
        # Eliminar archivo
        filepath.unlink()
        
        # Eliminar metadatos si existe
        meta_file = META_DIR / f'{filepath.name}.json'
        if meta_file.exists():
            meta_file.unlink()
        
        _invalidate_verify_result()
        return jsonify({'message': f'Archivo {filepath.name} eliminado correctamente'})
    except Exception as e:
        return jsonify({'error': f'Error al eliminar archivo: {str(e)}'}), 500


@app.route('/api/files/delete-all', methods=['POST'])
def delete_all_files():
    """Elimina TODOS los archivos de un tipo (des, ins, rep, int) para hacer una nueva inspección."""
    data = request.get_json() or {}
    file_type = data.get('type', '').lower()
    
    if file_type not in ('des', 'ins', 'rep', 'int'):
        return jsonify({'error': 'Tipo de archivo no válido (usa: des, ins, rep, int)'}), 400
    
    removed = 0
    errors = []
    
    def _delete_one(f):
        nonlocal removed
        f.unlink()
        meta_file = META_DIR / f'{f.name}.json'
        if meta_file.exists():
            meta_file.unlink()
        removed += 1
    
    # Estructura nueva: data/planta_{code}/{ext}/
    for ext_dir in sorted(DATA_DIR.glob(f'planta_*/{file_type}')):
        if not ext_dir.is_dir():
            continue
        for f in ext_dir.glob('*'):
            if f.suffix.lower() == f'.{file_type}':
                try:
                    _delete_one(f)
                except Exception as e:
                    errors.append(f'{f.name}: {str(e)}')
    
    # Estructura plana legacy: data/{ext}/
    old_dir = DATA_DIR / file_type
    if old_dir.exists() and old_dir.is_dir():
        for f in old_dir.glob('*'):
            if f.suffix.lower() == f'.{file_type}' and f.is_file():
                try:
                    _delete_one(f)
                except Exception as e:
                    errors.append(f'{f.name}: {str(e)}')
    
    _invalidate_verify_result()
    return jsonify({
        'message': f'Eliminados {removed} archivos .{file_type.upper()}',
        'removed': removed,
        'errors': errors
    })


def _get_verify_data(force_refresh=False):
    """Obtiene los datos de verificación con caching en memoria.
    
    Esto evita recalcular la verificación cuando se genera el PDF
    inmediatamente después de consultar /api/verify/pairs.
    """
    import time
    current_time = time.time()
    
    # Si el cache está expirado o se fuerza refresco
    if force_refresh or (current_time - VERIFY_CACHE['timestamp']) > VERIFY_CACHE['ttl']:
        VERIFY_CACHE['data'] = verify_pairs.build_verify_pairs_by_plant(str(DATA_DIR))
        VERIFY_CACHE['timestamp'] = current_time
    
    return VERIFY_CACHE['data']


@app.route('/api/verify/pairs')
def verify_pairs_endpoint():
    """Verificación por folio de pallet agrupada por planta.
    Empareja .INS y .DES, incluye .REP y .INT, y agrupa todo por planta."""
    res = _get_verify_data()
    # Guardar en historial cuando se consulta (abre el modal de verificación)
    # Usar planta 'ALL' como código especial para indicar consulta general
    add_to_verify_history('ALL', res.get('totals'), [])
    return jsonify(res)


@app.route('/api/verify/report.pdf')
def verify_report_pdf():
    """Genera y devuelve el informe PDF de verificación agrupado por planta.
    
    Optimización: Usa caching en memoria y genera PDF directamente en BytesIO
    para evitar escritura a disco innecesaria.
    """
    if report_pdf is None:
        return jsonify({
            'error': 'reportlab no está disponible en este build; '
                     'no se puede generar el PDF.'
        }), 500
    
    import time
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f'informe_verificacion_{stamp}.pdf'
    
    try:
        # Obtener datos con cache (si ya se calcularon recientemente, los reutiliza)
        res = _get_verify_data(force_refresh=True)
        
        # Generar PDF directamente en memoria
        pdf_buffer = BytesIO()
        report_pdf.build_report_pdf_by_plant(res, pdf_buffer)
        pdf_buffer.seek(0)
        
        # Enviar directamente desde memoria sin escribir a disco
        return Response(
            pdf_buffer.getvalue(),
            mimetype='application/pdf',
            headers={
                'Content-Disposition': f'attachment; filename="{filename}"',
                'Content-Length': str(len(pdf_buffer.getvalue())),
                'Cache-Control': 'no-cache, no-store, must-revalidate',
                'Pragma': 'no-cache',
                'Expires': '0'
            }
        )
    except Exception as e:
        return jsonify({'error': f'No se pudo generar el PDF: {e}'}), 500


@app.route('/api/verify/plant/<plant_code>.pdf')
def verify_plant_pdf(plant_code):
    """Genera y devuelve el informe PDF para una planta específica.
    
    Más eficiente que el PDF general porque solo procesa una planta.
    """
    if report_pdf is None:
        return jsonify({
            'error': 'reportlab no está disponible en este build; '
                     'no se puede generar el PDF.'
        }), 500
    
    try:
        # Obtener datos de la planta específica
        res = _get_verify_data()
        
        if plant_code not in res.get('plants', {}):
            return jsonify({'error': 'Planta no encontrada'}), 404
        
        # Construir estructura para build_report_pdf_by_plant
        # Necesitamos al menos un 'rows' para que genere tabla
        plant_data = res['plants'][plant_code]
        verify_result = {
            'plants': {plant_code: plant_data},
            'totals': {
                'des': plant_data.get('file_count', {}).get('des', 0),
                'ins': plant_data.get('file_count', {}).get('ins', 0),
                'rep': plant_data.get('file_count', {}).get('rep', 0),
                'int': plant_data.get('file_count', {}).get('int', 0),
                'det_files': plant_data.get('file_count', {}).get('det', 0),
                'n_plants': 1,
            },
            'errors': res.get('errors', [])
        }
        
        # Generar nombre del archivo
        filename = f'informe_planta_{plant_code}.pdf'
        
        # Crear PDF en memoria
        pdf_buffer = BytesIO()
        report_pdf.build_report_pdf_by_plant(verify_result, pdf_buffer)
        pdf_buffer.seek(0)
        
        # Enviar PDF
        return Response(
            pdf_buffer.getvalue(),
            mimetype='application/pdf',
            headers={
                'Content-Disposition': f'attachment; filename="{filename}"',
                'Content-Length': str(len(pdf_buffer.getvalue())),
                'Cache-Control': 'no-cache, no-store, must-revalidate',
                'Pragma': 'no-cache',
                'Expires': '0'
            }
        )
    except Exception as e:
        return jsonify({'error': f'No se pudo generar el PDF: {e}'}), 500


def _filter_rows_by_error(rows, filters):
    """Filtra filas según los tipos de error solicitados.
    
    Tipos de filtro:
    - 'despachos_sin_ins': Solo filas DES sin inspección previa (kind == 'unpaired_des')
    - 'error_fechas': Solo folios con error de fechas (flag_f = True)
    - 'error_cajas': Solo folios con error de cajas (flag_c = True)
    - 'error_mercados': Sólo filas con error de mercado (flag_m = True)
    
    Sin filtros devuelve todas las filas.
    """
    if not filters:
        return rows

    filtered = []
    for r in rows:
        include = False

        # Filtrar por despachos sin inspección (DES sin INS - kind == 'unpaired_des')
        if 'despachos_sin_ins' in filters and r.get('kind') == 'unpaired_des':
            include = True

        # Filtrar por error de fechas
        if 'error_fechas' in filters and r.get('flag_f', False):
            include = True

        # Filtrar por error de cajas
        if 'error_cajas' in filters and r.get('flag_c', False):
            include = True

        # Filtrar por error de mercados (incluye mercado secundario no habilitado)
        if 'error_mercados' in filters and (r.get('flag_m', False) or r.get('flag_m_sec', False)):
            include = True

        if include:
            filtered.append(r)

    return filtered


@app.route('/api/verify/generate-pdfs', methods=['POST'])
def verify_generate_pdfs():
    """Genera un PDF por planta y los guarda en una ruta elegida por el usuario.

    Body: {"destination": "<ruta>", "filters": ["despachos_sin_ins", "error_fechas", "error_cajas", "error_mercados"]}.  
    Estructura que crea:
        <destination>/<codigo_planta>/reporte_<codigo_planta>.pdf

    Opciones de filtrado por tipo de error:
      - "despachos_sin_ins": Solo filas sin par (DES sin INS o INS sin DES)
      - "error_fechas": Solo folios con error de fechas (flag_f = True)
      - "error_cajas": Solo folios con error de cajas (flag_c = True)
      - "error_mercados": Solo folios con error de mercado (flag_m = True)
    
    Si no se especifican filtros, se generan PDFs con TODOS los folios.

    Ejemplo: con destino /home/usuario/reportes y plantas 014 y 029:
        /home/usuario/reportes/014/reporte_014.pdf
        /home/usuario/reportes/029/reporte_029.pdf

    Devuelve la lista de archivos generados (y cualquier error parcial).
    """
    if report_pdf is None:
        return jsonify({
            'error': 'reportlab no está disponible en este build; '
                     'no se puede generar el PDF.'
        }), 500

    data = request.get_json(silent=True) or {}
    dest = (data.get('destination') or '').strip()
    if not dest:
        return jsonify({'error': 'Falta indicar la ruta donde guardar los PDFs'}), 400
    
    # Obtener filtros (si los hay)
    filters = data.get('filters', [])
    if filters is None:
        filters = []
    filters = [f for f in filters if f]  # Limpiar filtros vacíos

    # Validar / crear el directorio destino (admite ~ y rutas relativas)
    try:
        dest_path = Path(dest).expanduser()
        dest_path = dest_path.resolve()
        dest_path.mkdir(parents=True, exist_ok=True)
    except FileNotFoundError:
        return jsonify({'error': f'La ruta "{dest}" no existe o el disco/volumen no está disponible (comprobar letra de unidad y carpetas)'}), 400
    except PermissionError:
        return jsonify({'error': f'No hay permisos para crear o escribir en la ruta "{dest}"'}), 400
    except Exception as e:
        return jsonify({'error': f'No se pudo usar la ruta "{dest}": {type(e).__name__}: {e}'}), 400

    try:
        # Datos frescos: los PDFs deben reflejar el estado actual de los archivos
        res = _get_verify_data(force_refresh=True)
        plants = res.get('plants', {})
        if not plants:
            return jsonify({'error': 'No hay plantas con datos para generar los PDFs'}), 400

        generated, gen_errors = [], []
        for plant_code in sorted(plants.keys()):
            plant_data = plants[plant_code].copy()
            rows = plant_data.get('rows', [])
            
            # Aplicar filtros si se especificaron
            if filters:
                filtered_rows = _filter_rows_by_error(rows, filters)
            else:
                filtered_rows = rows
            
            # Actualizar plant_data con las filas filtradas.
            # Los filtros son exclusivamente sobre DES/INS; no incluir REP/INT/DET.
            plant_data['rows'] = filtered_rows
            if filters:
                plant_data['rep_rows'] = []
                plant_data['rep_summary'] = []
                plant_data['int_rows'] = []
                plant_data['det_rows'] = []
            
            # Calcular totales actualizados
            fc = plant_data.get('file_count', {})
            n_rows = len(filtered_rows)
            
            # Saltear plantas sin filas después de aplicar filtros
            if filters and n_rows == 0:
                continue
            
            verify_result = {
                'plants': {plant_code: plant_data},
                'totals': {
                    'des': fc.get('des', 0),
                    'ins': fc.get('ins', 0),
                    'rep': fc.get('rep', 0),
                    'int': fc.get('int', 0),
                    'det_files': fc.get('det', 0),
                    'n_plants': 1,
                    'n_rows_filtered': n_rows,
                    'filters_applied': filters if filters else None,
                },
                'errors': res.get('errors', []),
            }
            out_file = dest_path / plant_code / f'reporte_{plant_code}.pdf'
            try:
                out_file.parent.mkdir(parents=True, exist_ok=True)
                report_pdf.build_report_pdf_by_plant(verify_result, str(out_file))
                generated.append({'plant': plant_code, 'path': str(out_file), 'rows': n_rows})
            except Exception as e:
                gen_errors.append({'plant': plant_code, 'error': str(e)})

        # Mensaje si todos los PDFs estuvieron vacíos por filtros
        message = None
        if filters and not generated:
            message = 'Ningún folio coincide con los filtros seleccionados'
        
        return jsonify({
            'destination': str(dest_path),
            'files': generated,
            'errors': gen_errors,
            'count': len(generated),
            'message': message,
            'filters_applied': filters if filters else None,
        })
    except Exception as e:
        return jsonify({'error': f'No se pudieron generar los PDFs: {e}'}), 500


@app.route('/api/verify/generate-pdfs/download', methods=['POST'])
def verify_generate_pdfs_download():
    """Genera los PDFs por planta y los devuelve como un ZIP para descargar.

    Body: {"filters": ["despachos_sin_ins", "error_fechas", "error_cajas", "error_mercados"]}.
    No requiere ruta de destino: el navegador descarga el ZIP y el usuario
    elige dónde guardarlo (útil cuando la app corre en Docker/lejos o sin
    permisos de escritura en el servidor).

    Estructura del ZIP: <codigo_planta>/reporte_<codigo_planta>.pdf
    """
    if report_pdf is None:
        return jsonify({
            'error': 'reportlab no está disponible en este build; '
                     'no se puede generar el PDF.'
        }), 500

    data = request.get_json(silent=True) or {}
    filters = data.get('filters') or []
    filters = [f for f in filters if f]  # Limpiar filtros vacíos

    try:
        res = _get_verify_data(force_refresh=True)
        plants = res.get('plants', {})
        if not plants:
            return jsonify({'error': 'No hay plantas con datos para generar los PDFs'}), 400

        import zipfile
        zip_buf = BytesIO()
        generated = []
        with zipfile.ZipFile(zip_buf, 'w', zipfile.ZIP_DEFLATED) as zf:
            for plant_code in sorted(plants.keys()):
                plant_data = plants[plant_code].copy()
                rows = plant_data.get('rows', [])

                filtered_rows = _filter_rows_by_error(rows, filters) if filters else rows
                plant_data['rows'] = filtered_rows
                if filters:
                    plant_data['rep_rows'] = []
                    plant_data['rep_summary'] = []
                    plant_data['int_rows'] = []
                    plant_data['det_rows'] = []

                fc = plant_data.get('file_count', {})
                n_rows = len(filtered_rows)

                # Saltear plantas sin filas después de aplicar filtros
                if filters and n_rows == 0:
                    continue

                verify_result = {
                    'plants': {plant_code: plant_data},
                    'totals': {
                        'des': fc.get('des', 0),
                        'ins': fc.get('ins', 0),
                        'rep': fc.get('rep', 0),
                        'int': fc.get('int', 0),
                        'det_files': fc.get('det', 0),
                        'n_plants': 1,
                        'n_rows_filtered': n_rows,
                        'filters_applied': filters if filters else None,
                    },
                    'errors': res.get('errors', []),
                }
                pdf_buf = BytesIO()
                report_pdf.build_report_pdf_by_plant(verify_result, pdf_buf)
                zf.writestr(f'{plant_code}/reporte_{plant_code}.pdf', pdf_buf.getvalue())
                generated.append(plant_code)

            if not generated:
                return jsonify({
                    'error': 'Ningún folio coincide con los filtros seleccionados'
                }), 400

        zip_buf.seek(0)
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        suffix = '_con_filtros' if filters else ''
        filename = f'reportes_svd{suffix}_{stamp}.zip'
        return send_file(
            zip_buf,
            as_attachment=True,
            download_name=filename,
            mimetype='application/zip',
        )
    except Exception as e:
        return jsonify({'error': f'No se pudo generar el ZIP de PDFs: {e}'}), 500


@app.route('/api/verify/pairs/<plant_code>')
def verify_pairs_by_plant(plant_code):
    """Verificación para una planta específica (más eficiente que cargar todo)."""
    res = _get_verify_data()
    if plant_code in res.get('plants', {}):
        # Agregar al historial cuando se accede a una planta
        add_to_verify_history(plant_code, res.get('totals'), res.get('errors', []))
        return jsonify({
            'plant': res['plants'][plant_code],
            'totals': res['totals'],
            'errors': res.get('errors', [])
        })
    return jsonify({'error': 'Planta no encontrada', 'plants': {}}), 404


# === Historial de consultas ===

@app.route('/api/verify/history')
def get_verify_history_api():
    """Obtiene el historial de consultas de verificación"""
    return jsonify(get_verify_history(limit=100))


@app.route('/api/verify/history/clear', methods=['POST'])
def clear_verify_history_api():
    """Borra el historial de consultas"""
    return jsonify(clear_verify_history())


# === API Limpiar folios coincidentes ===

# --- Caché incremental de folios (evita re-parsear todos los archivos en cada análisis)
# Guarda .data/.meta/limpiar_folios_cache.json: {path -> {mtime, size, kind, folios}}.
# Solo se reparsan archivos nuevos o modificados (validados por mtime+size).

LIMPIAR_CACHE_FILE = META_DIR / 'limpiar_folios_cache.json'
_LIMPIAR_LOCK = threading.Lock()
_LIMPIAR_KINDS = ('ins', 'des', 'rep', 'det')


def _limpiar_extract_folios(kind, doc):
    """Extrae el conjunto de folio_pallet del documento parseado de cada tipo."""
    folios = set()
    if kind in ('ins', 'des'):
        for p in getattr(doc, 'pallets', None) or []:
            if getattr(p, 'folio_pallet', None):
                folios.add(str(p.folio_pallet))
    elif kind == 'rep':
        for e in getattr(doc, 'operaciones', None) or []:
            if getattr(e, 'folio_pallet', None):
                folios.add(str(e.folio_pallet))
    else:  # det
        for f in getattr(doc, 'folios', None) or []:
            folio = getattr(f, 'folio_pallet', None) or f
            if folio:
                folios.add(str(folio))
    return folios


def _limpiar_current_files():
    """Lista actual de archivos por tipo en data/planta_*/{ext}/ (misma estructura
    que list_files_with_meta), sin leer metadatos."""
    result = {k: [] for k in _LIMPIAR_KINDS}
    for plant_dir in sorted(DATA_DIR.glob('planta_*')):
        if not plant_dir.is_dir():
            continue
        for kind in _LIMPIAR_KINDS:
            ext_dir = plant_dir / kind
            if not ext_dir.is_dir():
                continue
            for f in sorted(ext_dir.glob('*')):
                if f.suffix.lower() == f'.{kind}' and f.is_file():
                    result[kind].append(str(f.relative_to(BASE_DIR)).replace(os.sep, '/'))
    return result


def build_limpiar_cache():
    """Construye/actualiza la caché incremental de folios por archivo.

    Devuelve (cache_files, stats) donde stats = {'total', 'cached', 'reparsed'}.
    Thread-safe: toda lectura-escritura del archivo pasa por _LIMPIAR_LOCK.
    """
    with _LIMPIAR_LOCK:
        cache_files = {}
        if LIMPIAR_CACHE_FILE.exists():
            try:
                with open(LIMPIAR_CACHE_FILE, 'r', encoding='utf-8') as fh:
                    data = json.load(fh)
                if isinstance(data, dict) and data.get('version') == 1:
                    cache_files = data.get('files', {})
            except Exception:
                cache_files = {}

        parsers = {
            'ins': parse_ins_file,
            'des': parse_des_file,
            'rep': parse_rep_file,
            'det': parse_det_file,
        }
        current = _limpiar_current_files()
        seen = set()
        cached_hits = 0
        reparsed = 0

        for kind in _LIMPIAR_KINDS:
            parser = parsers[kind]
            for rel in current[kind]:
                seen.add(rel)
                abs_path = BASE_DIR / rel
                entry = cache_files.get(rel)
                try:
                    st = abs_path.stat()
                except OSError:
                    continue  # ya no existe; la entrada stale se descarta abajo
                if entry and entry.get('mtime') == int(st.st_mtime * 1000) and entry.get('size') == st.st_size:
                    cached_hits += 1
                    continue
                try:
                    folios = sorted(_limpiar_extract_folios(kind, parser(str(abs_path))))
                except Exception:
                    folios = []
                cache_files[rel] = {
                    'mtime': int(st.st_mtime * 1000),
                    'size': st.st_size,
                    'kind': kind,
                    'folios': folios,
                }
                reparsed += 1

        # Descartar entradas de archivos eliminados
        for stale in list(cache_files):
            if stale not in seen:
                del cache_files[stale]

        tmp = LIMPIAR_CACHE_FILE.with_name(LIMPIAR_CACHE_FILE.name + '.tmp')
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump({'version': 1, 'updated_at': datetime.now().isoformat(),
                       'files': cache_files}, fh)
        tmp.replace(LIMPIAR_CACHE_FILE)

        return cache_files, {'total': len(seen), 'cached': cached_hits, 'reparsed': reparsed}


def _limpiar_compute(cache_files):
    """De la caché calcula folios coincidentes (INS ∩ DES) y archivos candidatos
    a eliminar (todos los .INS/.DES/.REP/.DET que contienen folios coincidentes)."""
    ins_folios = set()
    des_folios = set()
    for entry in cache_files.values():
        fs = set(entry.get('folios') or [])
        if entry.get('kind') == 'ins':
            ins_folios |= fs
        elif entry.get('kind') == 'des':
            des_folios |= fs
    matched = sorted(ins_folios & des_folios)
    matched_set = set(matched)
    candidates = {k: set() for k in _LIMPIAR_KINDS}
    for rel, entry in cache_files.items():
        kind = entry.get('kind')
        if kind in candidates and (set(entry.get('folios') or []) & matched_set):
            candidates[kind].add(rel)
    return matched, {k: sorted(v) for k, v in candidates.items()}


def limpiar_purge_cache(paths):
    """Elimina de la caché las entradas de archivos que ya no existen."""
    if not paths:
        return
    with _LIMPIAR_LOCK:
        try:
            if not LIMPIAR_CACHE_FILE.exists():
                return
            with open(LIMPIAR_CACHE_FILE, 'r', encoding='utf-8') as fh:
                data = json.load(fh)
            files = data.get('files', {})
            removed_any = False
            for p in paths:
                if files.pop(p, None) is not None:
                    removed_any = True
            if not removed_any:
                return
            tmp = LIMPIAR_CACHE_FILE.with_name(LIMPIAR_CACHE_FILE.name + '.tmp')
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump(data, fh)
            tmp.replace(LIMPIAR_CACHE_FILE)
        except Exception:
            pass  # la caché se reconstruye sola en el próximo análisis


@app.route('/api/limpiar/analizar', methods=['GET'])
def limpiar_analizar():
    """Pre-análisis de folios coincidentes usando la caché incremental.

    Solo se reparsan archivos nuevos o modificados; el resto se lee de la
    caché persistente. Devuelve los folios coincidentes, los archivos
    candidatos a eliminar y las estadísticas de caché.
    """
    t0 = time.time()
    try:
        cache_files, stats = build_limpiar_cache()
        matched, candidates = _limpiar_compute(cache_files)
        return jsonify({
            'ok': True,
            'matched_folios': matched,
            'matched_count': len(matched),
            'candidates': candidates,
            'files_to_delete': sum(len(candidates[k]) for k in _LIMPIAR_KINDS),
            'cache': {
                'total_files': stats['total'],
                'cached': stats['cached'],
                'reparsed': stats['reparsed'],
                'elapsed_ms': int((time.time() - t0) * 1000),
            },
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/limpiar/coincidencias', methods=['POST'])
def limpiar_coincidencias():
    """Elimina folios que tienen coincidencia entre inspecciones (.INS) y despachos (.DES).
    
    También elimina archivos de repaletizaciones (.REP) y anulaciones (.DET) 
    asociados a esos mismos folios.
    
    Reglas:
    - Un folio se considera coincidente si está en un archivo .INS Y en un archivo .DES
    - Se eliminan los archivos completos (.INS, .DES, .REP, .DET) que contienen folios coincidentes
    - Si un archivo queda vacío después de la eliminación, se borra
    - El análisis usa la caché incremental (build_limpiar_cache): solo reparsa
      archivos nuevos o modificados, por lo que la confirmación es rápida.
    
    Devuelve: {ins_removed, des_removed, rep_removed, det_removed, message}
    """
    result = {
        'ins_removed': 0,
        'des_removed': 0,
        'rep_removed': 0,
        'det_removed': 0,
        'message': ''
    }
    
    try:
        # Construir caché incremental y calcular folios coincidentes
        cache_files, _stats = build_limpiar_cache()
        matched_folios, candidates = _limpiar_compute(cache_files)
        
        # Eliminar archivos candidatos (todos los que contienen folios coincidentes)
        deleted_paths = set()
        for kind in _LIMPIAR_KINDS:
            for path in candidates[kind]:
                filepath = BASE_DIR / path
                if not filepath.exists():
                    continue
                try:
                    filepath.unlink()
                    # Eliminar metadatos si existe
                    meta_file = META_DIR / f'{filepath.name}.json'
                    if meta_file.exists():
                        meta_file.unlink()
                    result[f'{kind}_removed'] += 1
                    deleted_paths.add(path)
                except Exception:
                    pass
        
        # Mantener la caché coherente con los archivos eliminados
        limpiar_purge_cache(deleted_paths)
        
        total = (result['ins_removed'] + result['des_removed'] + 
                 result['rep_removed'] + result['det_removed'])
        
        result['message'] = f'Se eliminaron {total} archivo(s) de {len(matched_folios)} folio(s) coincidentes'
        
        # Invalidar cache de verificación
        _invalidate_verify_result()
        
        return jsonify(result)
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# === API Inspecciones persistentes ===

@app.route('/api/inspecciones')
def get_inspecciones_api():
    """Obtiene las inspecciones desde el almacenamiento persistente"""
    return jsonify(get_inspecciones(limit=100))


@app.route('/api/inspecciones', methods=['POST'])
def add_inspeccion_api():
    """Agrega una nueva inspección al almacenamiento persistente"""
    data = request.get_json() or {}
    if not data.get('folio_pallet'):
        return jsonify({'error': 'Folio pallet requerido'}), 400
    
    entry = add_inspeccion(data)
    return jsonify({'success': True, 'inspeccion': entry})


@app.route('/api/inspecciones/clear', methods=['POST'])
def clear_inspecciones_api():
    """Borra todas las inspecciones del almacenamiento persistente"""
    return jsonify(clear_inspecciones())


# Páginas principales

@app.route('/despachos')
def despachos_page():
    """Página de gestión de despachos"""
    return render_template('despachos.html', config=SAG_CONFIG)


@app.route('/reportes')
def reportes_page():
    """Página de gestión de reportes"""
    return render_template('reportes.html', config=SAG_CONFIG)


@app.route('/instalaciones')
def instalaciones_page():
    """Página de gestión de instalaciones"""
    return render_template('instalaciones.html', config=SAG_CONFIG)


@app.route('/database')
def database_page():
    """Página de base de datos"""
    return render_template('database.html', config=SAG_CONFIG)


@app.route('/videos')
def videos_page():
    """Página de videos tutoriales"""
    return render_template('videos.html', config=SAG_CONFIG)


@app.route('/analisis')
def analisis_page():
    """Página de análisis de datos"""
    return render_template('analisis.html', config=SAG_CONFIG)


@app.route('/interplanta')
def interplanta_page():
    """Página de despachos interplanta"""
    return render_template('interplanta.html', config=SAG_CONFIG)


@app.route('/anulaciones')
def anulaciones_page():
    """Página de anulaciones (archivos DET)"""
    return render_template('anulaciones.html', config=SAG_CONFIG)


# Nuevas rutas para carga múltiple y descarga

@app.route('/api/upload/multiple', methods=['POST'])
def upload_multiple_files():
    """Sube múltiples archivos y los organiza"""
    if 'files' not in request.files:
        return jsonify({'error': 'No files provided'}), 400
    
    files = request.files.getlist('files')
    uploaded = []
    errors = []
    
    for file in files:
        if file.filename == '':
            continue
        filename = secure_filename(file.filename)
        ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
        
        if ext not in SUPPORTED_EXTS:
            errors.append({'file': filename, 'error': 'Formato no soportado'})
            continue

        if ext in ('det', 'txt'):
            import tempfile
            with tempfile.NamedTemporaryFile(delete=False, suffix=f'.{ext}') as _tf:
                _tmp = _tf.name
            file.save(_tmp)
            transformed = transform_txt_file(_tmp, filename) if ext == 'txt' else None
            if transformed:
                uploaded.append({
                    'filename': transformed['new_name'],
                    'type': transformed['type'],
                    'status': 'nuevo',
                    'planta': transformed['planta'],
                    'transformed': True
                })
            else:
                planta_code = _extract_planta_from_path(filename)
                dest = DATA_DIR / planta_dirname(planta_code) / ext / filename
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():
                    shutil.move(_tmp, str(dest))
                    update_file_meta(dest, 'nuevo')
                uploaded.append({'filename': filename, 'type': ext, 'status': 'nuevo', 'planta': planta_code})
        else:
            planta_code = extract_planta_code(filename)
            dest = DATA_DIR / planta_dirname(planta_code) / ext / filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                file.save(str(dest))
                update_file_meta(dest, 'nuevo')
                uploaded.append({'filename': filename, 'type': ext, 'status': 'nuevo', 'planta': planta_code})
            else:
                uploaded.append({'filename': filename, 'type': ext, 'status': 'existent'})
    
    _invalidate_verify_result()
    return jsonify({
        'uploaded': uploaded,
        'total': len(uploaded),
        'transformed_count': sum(1 for u in uploaded if u.get('transformed')),
        'errors': errors
    })


@app.route('/api/download/<file_type>/<filename>')
def download_file(file_type, filename):
    """Descarga un archivo plano"""
    filepath = _resolve_file_path(file_type, filename)
    if filepath is None:
        return jsonify({'error': 'Archivo no encontrado'}), 404
    return send_file(filepath, as_attachment=True)


@app.route('/api/export/des/<filename>.xlsx')
def export_des_excel(filename):
    """Exporta archivo DES a Excel"""
    import pandas as pd
    from io import BytesIO
    
    filepath = _resolve_file_path('des', filename)
    if filepath is None:
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    try:
        des = parse_des_file(str(filepath))
        df = des_to_dataframe(des)
        
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Pallets')
        output.seek(0)
        
        return send_file(output, 
                        as_attachment=True, 
                        download_name=f'{filename}.xlsx',
                        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/export/rep/<filename>.xlsx')
def export_rep_excel(filename):
    """Exporta archivo REP a Excel"""
    import pandas as pd
    from io import BytesIO
    
    filepath = _resolve_file_path('rep', filename)
    if filepath is None:
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    try:
        rep = parse_rep_file(str(filepath))
        df = rep_to_dataframe(rep)
        
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Operaciones')
        output.seek(0)
        
        return send_file(output, 
                        as_attachment=True, 
                        download_name=f'{filename}.xlsx',
                        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/export/ins/<filename>.xlsx')
def export_ins_excel(filename):
    """Exporta archivo INS a Excel"""
    import pandas as pd
    from io import BytesIO
    
    filepath = _resolve_file_path('ins', filename)
    if filepath is None:
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    try:
        ins = parse_ins_file(str(filepath))
        df = ins_to_dataframe(ins)
        
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Pallets')
        output.seek(0)
        
        return send_file(output, 
                        as_attachment=True, 
                        download_name=f'{filename}.xlsx',
                        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/export/int/<filename>.xlsx')
def export_int_excel(filename):
    """Exporta archivo INT a Excel"""
    import pandas as pd
    from io import BytesIO
    
    filepath = _resolve_file_path('int', filename)
    if filepath is None:
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    try:
        int_val = parse_int_file(str(filepath))
        df = int_to_dataframe(int_val)
        
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Pallets')
        output.seek(0)
        
        return send_file(output, 
                        as_attachment=True, 
                        download_name=f'{filename}.xlsx',
                        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/migrate/plant-structure', methods=['POST'])
def migrate_plant_structure():
    """Migra archivos de la estructura plana a la estructura por planta."""
    moved = migrate_to_plant_structure()
    plants = list_plant_dirs()
    # Convert sets to lists for JSON serialization
    plants_list = {k: list(v) for k, v in plants.items()}
    _invalidate_verify_result()
    return jsonify({
        'message': f'Migración completada: {moved} archivo(s) movido(s) a estructura por planta',
        'moved': moved,
        'plants': plants_list,
    })


@app.errorhandler(404)
def not_found(e):
    return jsonify({'error': 'Recurso no encontrado'}), 404


@app.errorhandler(500)
def server_error(e):
    return jsonify({'error': 'Error interno del servidor'}), 500


@app.context_processor
def inject_user():
    """Inyecta el usuario actual en todas las plantillas.

    IMPORTANTE: debe definirse ANTES del bloque `if __name__ == '__main__'`,
    porque ese bloque termina en app.run() (que bloquea). Si se declarara
    después, al ejecutar `python3 app.py` o el .exe NUNCA se registraría y
    la navbar no vería user_email. Al importar (WSGI, tests) sí se
    ejecuta todo el módulo, pero para cubrir todos los modos se define aquí.
    """
    user_id = session.get('user_id')
    user_email = session.get('user_email')
    from db import get_user_by_id
    user = None
    if user_id:
        user = get_user_by_id(user_id)
    return dict(user=user, user_email=user_email, user_id=user_id)


if __name__ == '__main__':
    # Directorios de datos y organización
    DATA_DIR = BASE_DIR / 'data'
    IMPORT_DIR = BASE_DIR / 'imports'
    STATIC_DIR = BASE_DIR / 'static'
    
    # Crear estructura
    DATA_DIR.mkdir(exist_ok=True)
    IMPORT_DIR.mkdir(exist_ok=True)
    for folder in ['des', 'rep', 'ins', 'int']:
        (DATA_DIR / folder).mkdir(exist_ok=True)
    STATIC_DIR.mkdir(exist_ok=True)
    
    # Migrar archivos de estructura plana a estructura por planta
    _moved = migrate_to_plant_structure()
    if _moved:
        print(f'[Migración] {_moved} archivo(s) movido(s) a estructura por planta')

    # Convertir .txt a su tipo nativo (DES/INS/REP/INT/DET) si se detecta
    _n_txt = transform_existing_txts()
    if _n_txt:
        print(f'[TXT] {_n_txt} archivo(s) .txt convertido(s) a su tipo nativo')
    
    # Copiar archivos de datos si existen
    import shutil
    
    # Copiar sagmod.mdb
    source_mdb = '/home/vichop/Descargas/InstaladorSVD/Instalador SVD/sagmod.mdb'
    if os.path.exists(source_mdb):
        dest_mdb = BASE_DIR / '.data' / 'sagmod.mdb'
        dest_mdb.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_mdb, dest_mdb)
    
    
    # Copiar videos
    video_dirs = [
        '/home/vichop/Descargas/InstaladorSVD/Instalador SVD'
    ]

    # Copiar archivos planos si aún no existen (estructura por planta)
    planos_dir = '/home/vichop/Documentos/SAG/Archivos Planos/Planos 07-12-2026'
    if os.path.exists(planos_dir):
        for ext in ['des', 'rep', 'ins', 'int']:
            for f in os.listdir(planos_dir):
                if f.lower().endswith(f'.{ext}'):
                    planta_code = extract_planta_code(f)
                    dest = DATA_DIR / planta_dirname(planta_code) / ext / f
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if not dest.exists():
                        shutil.copy2(os.path.join(planos_dir, f), str(dest))

    videos_dir = STATIC_DIR / 'videos'
    videos_dir.mkdir(exist_ok=True)
    
    for src in video_dirs:
        for f in Path(src).glob('*.avi'):
            dest = videos_dir / f.name
            if not dest.exists():
                shutil.copy2(f, dest)
    
    # Iniciar servidor
    # Detectar si se ejecuta como ejecutable (pyinstaller --onefile)
    if __name__ == '__main__':
        if getattr(sys, 'frozen', False):
            # Modo ejecutable: el punto de entrada startup.py crea la ventana
            # nativa WebView y ejecuta Flask en segundo plano.
            # Este fallback solo inicia Flask si app.py se ejecuta directamente.
            app.run(host='127.0.0.1', port=5000, debug=False, use_reloader=False)
        else:
            # Modo desarrollo
            app.run(host='0.0.0.0', port=5000, debug=True)
