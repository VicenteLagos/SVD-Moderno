#!/usr/bin/env python3
"""
SVD Modern App - Software de Gestión Sanitaria Vegetal
Aplicación web moderna para el Programa Origen del SAG
"""
import os
import sys
import json
import shutil
from datetime import datetime
from pathlib import Path
from werkzeug.utils import secure_filename

# Agregar parsers al path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import Flask, render_template, request, jsonify, send_file, send_from_directory, Response
from flask_cors import CORS
from io import BytesIO
from parsers.des_parser import parse_des_file, des_to_dataframe
from parsers.rep_parser import parse_rep_file, rep_to_dataframe
from parsers.ins_parser import parse_ins_file, ins_to_dataframe
from parsers.int_parser import parse_int_file, int_to_dataframe
from parsers.det_parser import parse_det_file, det_to_dataframe, extract_det_planta_code
from parsers.mdb_parser import MDBParser, get_database_summary
from parsers.planta_helper import extract_planta_code, planta_dirname
from parsers.flat_io import detect_content_type, read_flat_file, detect_flat_type, txt_to_native_name
import verify_pairs
try:
    import report_pdf
except Exception:  # si reportlab no está en el build, la app sigue funcionando
    report_pdf = None

app = Flask(__name__, 
            static_folder='static',
            template_folder='templates')
CORS(app)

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

    Devuelve dict {type, new_name, planta, path} si se transformó,
    o None si el tipo no se pudo determinar (queda como .txt).
    """
    try:
        content = read_flat_file(str(txt_file))
        ttype = detect_flat_type(content, original_name)
    except Exception:
        return None
    if not ttype:
        return None
    new_name = txt_to_native_name(original_name, ttype)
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
        code = pd.name.replace('planta_', '')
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
        planta_code = plant_dir.name.replace('planta_', '')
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
VERIFY_CACHE = {
    'data': None,
    'timestamp': 0,
    'ttl': 2  # 2 segundos de TTL
}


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
        return jsonify(resp)
    else:
        planta_code = extract_planta_code(filename)
        dest = DATA_DIR / planta_dirname(planta_code) / ext / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        file.save(str(dest))
    update_file_meta(dest, 'nuevo')
    return jsonify({'message': 'Archivo subido y organizado', 'filename': filename, 'status': 'nuevo', 'planta': planta_code})


@app.route('/api/upload/folder', methods=['POST'])
def upload_folder():
    """Sube una carpeta completa de archivos planos"""
    if 'folder' not in request.files:
        return jsonify({'error': 'No folder provided'}), 400
    
    files = request.files.getlist('folder')
    uploaded = []
    errors = []
    
    for file in files:
        if file.filename == '':
            continue
        filename = secure_filename(file.filename)
        ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
        
        if ext not in ['des', 'rep', 'ins', 'int', 'det', 'txt']:
            errors.append({'file': filename, 'error': 'Formato no soportado'})
            continue

        if ext in ('det', 'txt'):
            import tempfile
            with tempfile.NamedTemporaryFile(delete=False, suffix=f'.{ext}') as _tf:
                _tmp = _tf.name
            file.save(_tmp)
            transformed = transform_txt_file(_tmp, filename) if ext == 'txt' else None
            if transformed:
                # transform_txt_file ya movió el archivo a su carpeta nativa
                planta_code = transformed['planta']
                uploaded.append({'filename': transformed['new_name'], 'type': transformed['type'],
                                 'status': 'nuevo', 'planta': planta_code, 'transformed': True})
            else:
                planta_code = _planta_code_for(ext, filename, _tmp)
                dest = DATA_DIR / planta_dirname(planta_code) / ext / filename
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():  # Solo subir si no existe
                    shutil.move(_tmp, str(dest))
                    update_file_meta(dest, 'nuevo')
                    uploaded.append({'filename': filename, 'type': ext, 'status': 'nuevo', 'planta': planta_code})
                else:
                    if os.path.exists(_tmp):
                        os.unlink(_tmp)
                    uploaded.append({'filename': filename, 'type': ext, 'status': 'existent'})
        else:
            planta_code = extract_planta_code(filename)
            dest = DATA_DIR / planta_dirname(planta_code) / ext / filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():  # Solo subir si no existe
                file.save(str(dest))
                # Crear metadato como nuevo
                update_file_meta(dest, 'nuevo')
                uploaded.append({'filename': filename, 'type': ext, 'status': 'nuevo', 'planta': planta_code})
            else:
                uploaded.append({'filename': filename, 'type': ext, 'status': 'existent'})
    
    return jsonify({
        'uploaded': uploaded,
        'errors': errors,
        'total': len(uploaded)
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


@app.route('/api/verify/generate-pdfs', methods=['POST'])
def verify_generate_pdfs():
    """Genera un PDF por planta y los guarda en una ruta elegida por el usuario.

    Body: {"destination": "<ruta>"}.  Estructura que crea:
        <destination>/<codigo_planta>/reporte_<codigo_planta>.pdf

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

    # Validar / crear el directorio destino (admite ~ y rutas relativas)
    try:
        dest_path = Path(dest).expanduser()
        dest_path = dest_path.resolve()
        dest_path.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        return jsonify({'error': f'No se pudo usar la ruta "{dest}": {e}'}), 400

    try:
        # Datos frescos: los PDFs deben reflejar el estado actual de los archivos
        res = _get_verify_data(force_refresh=True)
        plants = res.get('plants', {})
        if not plants:
            return jsonify({'error': 'No hay plantas con datos para generar los PDFs'}), 400

        generated, gen_errors = [], []
        for plant_code in sorted(plants.keys()):
            plant_data = plants[plant_code]
            fc = plant_data.get('file_count', {})
            verify_result = {
                'plants': {plant_code: plant_data},
                'totals': {
                    'des': fc.get('des', 0),
                    'ins': fc.get('ins', 0),
                    'rep': fc.get('rep', 0),
                    'int': fc.get('int', 0),
                    'det_files': fc.get('det', 0),
                    'n_plants': 1,
                },
                'errors': res.get('errors', []),
            }
            out_file = dest_path / plant_code / f'reporte_{plant_code}.pdf'
            try:
                out_file.parent.mkdir(parents=True, exist_ok=True)
                report_pdf.build_report_pdf_by_plant(verify_result, str(out_file))
                generated.append({'plant': plant_code, 'path': str(out_file)})
            except Exception as e:
                gen_errors.append({'plant': plant_code, 'error': str(e)})

        return jsonify({
            'destination': str(dest_path),
            'files': generated,
            'errors': gen_errors,
            'count': len(generated),
        })
    except Exception as e:
        return jsonify({'error': f'No se pudieron generar los PDFs: {e}'}), 500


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

@app.route('/api/limpiar/coincidencias', methods=['POST'])
def limpiar_coincidencias():
    """Elimina folios que tienen coincidencia entre inspecciones (.INS) y despachos (.DES).
    
    También elimina archivos de repaletizaciones (.REP) y anulaciones (.DET) 
    asociados a esos mismos folios.
    
    Reglas:
    - Un folio se considera coincidente si está en un archivo .INS Y en un archivo .DES
    - Se eliminan los archivos completos (.INS, .DES, .REP, .DET) que contienen folios coincidentes
    - Si un archivo queda vacío después de la eliminación, se borra
    
    Devuelve: {ins_removed, des_removed, rep_removed, det_removed, message}
    """
    import shutil
    from parsers.ins_parser import parse_ins_file
    from parsers.des_parser import parse_des_file
    from parsers.rep_parser import parse_rep_file
    from parsers.det_parser import parse_det_file
    
    result = {
        'ins_removed': 0,
        'des_removed': 0,
        'rep_removed': 0,
        'det_removed': 0,
        'message': ''
    }
    
    try:
        # Obtener la lista de archivos con sus folios
        files = list_files_with_meta()
        
        # Construir mapas de folio -> archivos
        ins_folios_to_file = {}  # folio -> [(filename, path)]
        des_folios_to_file = {}
        rep_folios_to_file = {}
        det_folios_to_file = {}
        
        # Procesar inspecciones
        for ins_file in files.get('ins', []):
            try:
                filepath = BASE_DIR / ins_file['path']
                with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
                doc = parse_ins_file(str(filepath))
                for p in doc.pallets:
                    if p.folio_pallet:
                        folio = str(p.folio_pallet)
                        if folio not in ins_folios_to_file:
                            ins_folios_to_file[folio] = []
                        ins_folios_to_file[folio].append((ins_file['name'], ins_file['path']))
            except Exception as e:
                continue
        
        # Procesar despachos
        for des_file in files.get('des', []):
            try:
                filepath = BASE_DIR / des_file['path']
                with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
                doc = parse_des_file(str(filepath))
                for p in doc.pallets:
                    if p.folio_pallet:
                        folio = str(p.folio_pallet)
                        if folio not in des_folios_to_file:
                            des_folios_to_file[folio] = []
                        des_folios_to_file[folio].append((des_file['name'], des_file['path']))
            except Exception as e:
                continue
        
        # Procesar repaletizaciones
        for rep_file in files.get('rep', []):
            try:
                filepath = BASE_DIR / rep_file['path']
                with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
                doc = parse_rep_file(str(filepath))
                for entry in doc.operaciones:
                    if entry.folio_pallet:
                        folio = str(entry.folio_pallet)
                        if folio not in rep_folios_to_file:
                            rep_folios_to_file[folio] = []
                        rep_folios_to_file[folio].append((rep_file['name'], rep_file['path']))
            except Exception as e:
                continue
        
        # Procesar anulaciones (DET)
        for det_file in files.get('det', []):
            try:
                filepath = BASE_DIR / det_file['path']
                with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
                doc = parse_det_file(str(filepath))
                if hasattr(doc, 'folios') and doc.folios:
                    for folio_obj in doc.folios:
                        folio = str(folio_obj.folio_pallet) if hasattr(folio_obj, 'folio_pallet') else str(folio_obj)
                        if folio not in det_folios_to_file:
                            det_folios_to_file[folio] = []
                        det_folios_to_file[folio].append((det_file['name'], det_file['path']))
            except Exception as e:
                continue
        
        # Encontrar folios coincidentes (INS + DES)
        matched_folios = set(ins_folios_to_file.keys()) & set(des_folios_to_file.keys())
        
        # Construir conjuntos de archivos a eliminar
        ins_files_to_delete = set(ins_folios_to_file[folio][0][1] for folio in matched_folios 
                                   if folio in ins_folios_to_file)
        des_files_to_delete = set(des_folios_to_file[folio][0][1] for folio in matched_folios 
                                   if folio in des_folios_to_file)
        rep_files_to_delete = set(
            path for folio in matched_folios 
            if folio in rep_folios_to_file 
            for (_, path) in rep_folios_to_file[folio]
        )
        det_files_to_delete = set(
            path for folio in matched_folios 
            if folio in det_folios_to_file 
            for (_, path) in det_folios_to_file[folio]
        )
        
        # Eliminar archivos .INS
        for path in ins_files_to_delete:
            filepath = BASE_DIR / path
            if filepath.exists():
                try:
                    filepath.unlink()
                    # Eliminar metadatos si existe
                    meta_file = META_DIR / f'{filepath.name}.json'
                    if meta_file.exists():
                        meta_file.unlink()
                    result['ins_removed'] += 1
                except Exception:
                    pass
        
        # Eliminar archivos .DES
        for path in des_files_to_delete:
            filepath = BASE_DIR / path
            if filepath.exists():
                try:
                    filepath.unlink()
                    # Eliminar metadatos si existe
                    meta_file = META_DIR / f'{filepath.name}.json'
                    if meta_file.exists():
                        meta_file.unlink()
                    result['des_removed'] += 1
                except Exception:
                    pass
        
        # Eliminar archivos .REP
        for path in rep_files_to_delete:
            filepath = BASE_DIR / path
            if filepath.exists():
                try:
                    filepath.unlink()
                    # Eliminar metadatos si existe
                    meta_file = META_DIR / f'{filepath.name}.json'
                    if meta_file.exists():
                        meta_file.unlink()
                    result['rep_removed'] += 1
                except Exception:
                    pass
        
        # Eliminar archivos .DET
        for path in det_files_to_delete:
            filepath = BASE_DIR / path
            if filepath.exists():
                try:
                    filepath.unlink()
                    # Eliminar metadatos si existe
                    meta_file = META_DIR / f'{filepath.name}.json'
                    if meta_file.exists():
                        meta_file.unlink()
                    result['det_removed'] += 1
                except Exception:
                    pass
        
        total = (result['ins_removed'] + result['des_removed'] + 
                 result['rep_removed'] + result['det_removed'])
        result['message'] = f'Se eliminaron {total} archivo(s) de {len(matched_folios)} folio(s) coincidentes'
        
        # Invalidar cache de verificación
        VERIFY_CACHE['data'] = None
        VERIFY_CACHE['timestamp'] = 0
        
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
        
        if ext not in ['des', 'rep', 'ins', 'int', 'det', 'txt']:
            errors.append({'file': filename, 'error': 'Formato no soportado'})
            continue

        if ext in ('det', 'txt'):
            import tempfile
            with tempfile.NamedTemporaryFile(delete=False, suffix=f'.{ext}') as _tf:
                _tmp = _tf.name
            file.save(_tmp)
            planta_code = _planta_code_for(ext, filename, _tmp)
            dest = DATA_DIR / planta_dirname(planta_code) / ext / filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(_tmp, str(dest))
        else:
            planta_code = extract_planta_code(filename)
            dest = DATA_DIR / planta_dirname(planta_code) / ext / filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            file.save(str(dest))
        # Marcar como nuevo
        update_file_meta(dest, 'nuevo')
        uploaded.append({'filename': filename, 'type': ext, 'status': 'nuevo', 'planta': planta_code})
    
    return jsonify({
        'uploaded': uploaded,
        'errors': errors,
        'total': len(uploaded)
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


# === API Limpiar (eliminar folios coincidentes) ===

@app.route('/api/limpiar/coincidencias', methods=['POST'])
def limpiar_coincidencias():
    """Elimina folios que tienen coincidencia entre inspecciones (.INS) y despachos (.DES).
    
    También elimina archivos de repaletizaciones (.REP) y anulaciones (.DET) 
    asociados a esos mismos folios.
    
    Reglas:
    - Un folio se considera coincidente si está en un archivo .INS Y en un archivo .DES
    - Se eliminan los archivos completos (.INS, .DES, .REP, .DET) que contienen folios coincidentes
    - Si un archivo queda vacío después de la eliminación, se borra
    
    Devuelve: {ins_removed, des_removed, rep_removed, det_removed, message}
    """
    import shutil
    from parsers.ins_parser import parse_ins_file
    from parsers.des_parser import parse_des_file
    from parsers.rep_parser import parse_rep_file
    from parsers.det_parser import parse_det_file
    
    result = {
        'ins_removed': 0,
        'des_removed': 0,
        'rep_removed': 0,
        'det_removed': 0,
        'message': ''
    }
    
    try:
        # Obtener la lista de archivos con sus folios
        files = list_files_with_meta()
        
        # Construir mapas de folio -> archivos
        ins_folios_to_file = {}  # folio -> [(filename, path)]
        des_folios_to_file = {}
        rep_folios_to_file = {}
        det_folios_to_file = {}
        
        # Procesar inspecciones
        for ins_file in files.get('ins', []):
            try:
                filepath = BASE_DIR / ins_file['path']
                with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
                doc = parse_ins_file(str(filepath))
                for p in doc.pallets:
                    if p.folio_pallet:
                        folio = str(p.folio_pallet)
                        if folio not in ins_folios_to_file:
                            ins_folios_to_file[folio] = []
                        ins_folios_to_file[folio].append((ins_file['name'], ins_file['path']))
            except Exception as e:
                continue
        
        # Procesar despachos
        for des_file in files.get('des', []):
            try:
                filepath = BASE_DIR / des_file['path']
                with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
                doc = parse_des_file(str(filepath))
                for p in doc.pallets:
                    if p.folio_pallet:
                        folio = str(p.folio_pallet)
                        if folio not in des_folios_to_file:
                            des_folios_to_file[folio] = []
                        des_folios_to_file[folio].append((des_file['name'], des_file['path']))
            except Exception as e:
                continue
        
        # Procesar repaletizaciones
        for rep_file in files.get('rep', []):
            try:
                filepath = BASE_DIR / rep_file['path']
                with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
                doc = parse_rep_file(str(filepath))
                for entry in doc.operaciones:
                    if entry.folio_pallet:
                        folio = str(entry.folio_pallet)
                        if folio not in rep_folios_to_file:
                            rep_folios_to_file[folio] = []
                        rep_folios_to_file[folio].append((rep_file['name'], rep_file['path']))
            except Exception as e:
                continue
        
        # Procesar anulaciones (DET)
        for det_file in files.get('det', []):
            try:
                filepath = BASE_DIR / det_file['path']
                with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
                doc = parse_det_file(str(filepath))
                if hasattr(doc, 'folios') and doc.folios:
                    for folio_obj in doc.folios:
                        folio = str(folio_obj.folio_pallet) if hasattr(folio_obj, 'folio_pallet') else str(folio_obj)
                        if folio not in det_folios_to_file:
                            det_folios_to_file[folio] = []
                        det_folios_to_file[folio].append((det_file['name'], det_file['path']))
            except Exception as e:
                continue
        
        # Encontrar folios coincidentes (INS + DES)
        matched_folios = set(ins_folios_to_file.keys()) & set(des_folios_to_file.keys())
        
        # Construir conjuntos de archivos a eliminar
        ins_files_to_delete = set(ins_folios_to_file[folio][0][1] for folio in matched_folios 
                                   if folio in ins_folios_to_file)
        des_files_to_delete = set(des_folios_to_file[folio][0][1] for folio in matched_folios 
                                   if folio in des_folios_to_file)
        rep_files_to_delete = set(
            path for folio in matched_folios 
            if folio in rep_folios_to_file 
            for (_, path) in rep_folios_to_file[folio]
        )
        det_files_to_delete = set(
            path for folio in matched_folios 
            if folio in det_folios_to_file 
            for (_, path) in det_folios_to_file[folio]
        )
        
        # Eliminar archivos .INS
        for path in ins_files_to_delete:
            filepath = BASE_DIR / path
            if filepath.exists():
                try:
                    filepath.unlink()
                    # Eliminar metadatos si existe
                    meta_file = META_DIR / f'{filepath.name}.json'
                    if meta_file.exists():
                        meta_file.unlink()
                    result['ins_removed'] += 1
                except Exception:
                    pass
        
        # Eliminar archivos .DES
        for path in des_files_to_delete:
            filepath = BASE_DIR / path
            if filepath.exists():
                try:
                    filepath.unlink()
                    # Eliminar metadatos si existe
                    meta_file = META_DIR / f'{filepath.name}.json'
                    if meta_file.exists():
                        meta_file.unlink()
                    result['des_removed'] += 1
                except Exception:
                    pass
        
        # Eliminar archivos .REP
        for path in rep_files_to_delete:
            filepath = BASE_DIR / path
            if filepath.exists():
                try:
                    filepath.unlink()
                    # Eliminar metadatos si existe
                    meta_file = META_DIR / f'{filepath.name}.json'
                    if meta_file.exists():
                        meta_file.unlink()
                    result['rep_removed'] += 1
                except Exception:
                    pass
        
        # Eliminar archivos .DET
        for path in det_files_to_delete:
            filepath = BASE_DIR / path
            if filepath.exists():
                try:
                    filepath.unlink()
                    # Eliminar metadatos si existe
                    meta_file = META_DIR / f'{filepath.name}.json'
                    if meta_file.exists():
                        meta_file.unlink()
                    result['det_removed'] += 1
                except Exception:
                    pass
        
        total = (result['ins_removed'] + result['des_removed'] + 
                 result['rep_removed'] + result['det_removed'])
        result['message'] = f'Se eliminaron {total} archivo(s) de {len(matched_folios)} folio(s) coincidentes'
        
        # Invalidar cache de verificación
        VERIFY_CACHE['data'] = None
        VERIFY_CACHE['timestamp'] = 0
        
        return jsonify(result)
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# === Funciones de almacenamiento de inspecciones ===

INSPECCIONES_FILE = BASE_DIR / '.data' / 'inspecciones.json'

def get_inspecciones(limit=100):
    """Obtiene las inspecciones desde el archivo JSON de almacenamiento persistente"""
    try:
        if INSPECCIONES_FILE.exists():
            with open(INSPECCIONES_FILE, 'r') as f:
                data = json.load(f)
                if isinstance(data, list):
                    return {'inspecciones': data[:limit], 'total': len(data)}
        return {'inspecciones': [], 'total': 0}
    except Exception:
        return {'inspecciones': [], 'total': 0}

def add_inspeccion(data):
    """Agrega una nueva inspección al almacenamiento persistente"""
    try:
        # Cargar datos existentes
        if INSPECCIONES_FILE.exists():
            with open(INSPECCIONES_FILE, 'r') as f:
                inspecciones = json.load(f)
        else:
            inspecciones = []
        
        if not isinstance(inspecciones, list):
            inspecciones = []
        
        # Crear la entrada
        entry = {
            'folio_pallet': data.get('folio_pallet'),
            'planta_code': data.get('planta_code', ''),
            'especie': data.get('especie', ''),
            'fecha': data.get('fecha', ''),
            'cajas': data.get('cajas', 1),
            'created_at': datetime.now().isoformat()
        }
        
        inspecciones.append(entry)
        
        # Guardar
        INSPECCIONES_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(INSPECCIONES_FILE, 'w') as f:
            json.dump(inspecciones, f, indent=2)
        
        return entry
    except Exception:
        return None

def clear_inspecciones():
    """Borra todas las inspecciones del almacenamiento persistente"""
    try:
        if INSPECCIONES_FILE.exists():
            INSPECCIONES_FILE.unlink()
        # Crear archivo vacío
        INSPECCIONES_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(INSPECCIONES_FILE, 'w') as f:
            json.dump([], f)
        return {'success': True, 'message': 'Se borraron todas las inspecciones'}
    except Exception as e:
        return {'success': False, 'error': str(e)}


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
            # Modo ejecutable: abrir la app en el navegador y comprobar
            # actualizaciones en silencio (sin redirigir a GitHub).
            import webbrowser
            import threading

            url = "http://127.0.0.1:5000"

            def open_browser():
                import time
                time.sleep(1)
                webbrowser.open(url)

            # Comprobación de actualización en background y silenciosa.
            # El resultado se guarda en UPDATE_STATUS y lo expone /api/update;
            # la interfaz web decide si mostrarlo. NUNCA abre el navegador.
            def check_update_thread():
                try:
                    from updater import check_update_silent
                    UPDATE_STATUS['result'] = check_update_silent()
                    UPDATE_STATUS['checked'] = True
                except Exception:
                    # Sin red / error: no interrumpir, la app sigue funcionando
                    UPDATE_STATUS['checked'] = True

            threading.Thread(target=open_browser, daemon=True).start()
            threading.Thread(target=check_update_thread, daemon=True).start()
            app.run(host='127.0.0.1', port=5000, debug=False, use_reloader=False)
        else:
            # Modo desarrollo
            app.run(host='0.0.0.0', port=5000, debug=True)