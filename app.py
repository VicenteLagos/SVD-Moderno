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

from flask import Flask, render_template, request, jsonify, send_file, send_from_directory
from flask_cors import CORS
from parsers.des_parser import parse_des_file, des_to_dataframe
from parsers.rep_parser import parse_rep_file, rep_to_dataframe
from parsers.ins_parser import parse_ins_file, ins_to_dataframe
from parsers.int_parser import parse_int_file, int_to_dataframe
from parsers.mdb_parser import MDBParser, get_database_summary
import verify_pairs
try:
    import report_pdf
except Exception:  # si reportlab no está en el build, la app sigue funcionando
    report_pdf = None

app = Flask(__name__, 
            static_folder='static',
            template_folder='templates')
CORS(app)

# Configuración de rutas
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / 'data'
IMPORT_DIR = BASE_DIR / 'imports'
STATIC_DIR = BASE_DIR / 'static'
META_DIR = DATA_DIR / '.meta'  # Directorio para almacenar metadatos

# Crear estructura de directorios
DATA_DIR.mkdir(exist_ok=True)
IMPORT_DIR.mkdir(exist_ok=True)
META_DIR.mkdir(exist_ok=True)
for folder in ['des', 'rep', 'ins', 'int']:
    (DATA_DIR / folder).mkdir(exist_ok=True)
STATIC_DIR.mkdir(exist_ok=True)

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

def list_files_with_meta():
    """Lista los archivos con sus estados, ordenados con 'nuevo' primero y 'visto' al final"""
    files = {'des': [], 'rep': [], 'ins': [], 'int': []}
    for ext in files.keys():
        for f in (DATA_DIR / ext).glob('*'):
            # Match both lowercase and uppercase extensions
            if f.suffix.lower() == f'.{ext}':
                meta = get_file_meta(f)
                files[ext].append({
                    'name': f.name,
                    # Separadores forward-slash en todas las plataformas:
                    # en Windows str(Path) usa \, que corrompe los
                    # handlers inline JS del frontend (escapes octales)
                    # y las URLs de los endpoints de detalle.
                    'path': str(f.relative_to(BASE_DIR)).replace(os.sep, '/'),
                    'size': f.stat().st_size,
                    'uploaded_at': meta.get('uploaded_at', ''),
                    'status': meta.get('status', 'nuevo'),
                    'last_opened': meta.get('last_opened')
                })
        # Ordenar: nuevo primero, visto al final
        files[ext].sort(key=lambda x: (0 if x['status'] == 'nuevo' else 1, x['name']))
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


# Rutas para base de datos

@app.route('/api/database/metadata')
def database_metadata():
    """Metadatos de la base de datos"""
    mdb_path = DATA_DIR / 'sagmod.mdb'
    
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
    mdb_path = DATA_DIR / 'sagmod.mdb'
    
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
    """Mueve archivos desde /imports a /data/{ext}"""
    count = 0
    if IMPORT_DIR.exists():
        for f in IMPORT_DIR.iterdir():
            if f.is_file():
                ext = f.suffix.lower().replace('.', '')
                if ext in ['des', 'rep', 'ins', 'int']:
                    dest = DATA_DIR / ext / f.name
                    shutil.move(str(f), str(dest))
                    # Crear metadato de nuevo archivo
                    update_file_meta(dest, 'nuevo')
                    count += 1
    return jsonify({'message': f'Organizados {count} archivos'})


@app.route('/api/upload', methods=['POST'])
def upload_file():
    """Sube un archivo y lo organiza"""
    if 'file' not in request.files:
        return jsonify({'error': 'No file'}), 400
    file = request.files['file']
    filename = secure_filename(file.filename)
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    
    if ext not in ['des', 'rep', 'ins', 'int']:
        return jsonify({'error': 'Formato no soportado'}), 400
        
    dest = DATA_DIR / ext / filename
    file.save(str(dest))
    # Marcar como nuevo
    update_file_meta(dest, 'nuevo')
    return jsonify({'message': 'Archivo subido y organizado', 'filename': filename, 'status': 'nuevo'})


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
        
        if ext not in ['des', 'rep', 'ins', 'int']:
            errors.append({'file': filename, 'error': 'Formato no soportado'})
            continue
        
        dest = DATA_DIR / ext / filename
        if not dest.exists():  # Solo subir si no existe
            file.save(str(dest))
            # Crear metadato como nuevo
            update_file_meta(dest, 'nuevo')
            uploaded.append({'filename': filename, 'type': ext, 'status': 'nuevo'})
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


@app.route('/api/verify/pairs')
def verify_pairs_endpoint():
    """Verificación por folio de pallet: empareja .INS y .DES y marca errores
    C (cajas), M (mercado) y F (fechas). Sirve al modal Verificar."""
    pending_file = str(META_DIR / 'verificacion_pending.json')
    res = verify_pairs.build_verify_pairs(
        str(DATA_DIR / 'des'), str(DATA_DIR / 'ins'), pending_file
    )
    return jsonify(res)


@app.route('/api/verify/pending', methods=['POST'])
def mark_pending():
    """Marca una fila del informe como 'pendiente de revisión'.
    
    Body JSON: {sif: "N°Sif", des_corr: "corr".json, kind: "pair"|"unpaired_ins"|"unpaired_des"}
    """
    data = request.get_json()
    sif = data.get('sif')
    des_corr = data.get('des_corr')
    kind = data.get('kind', 'pair')
    
    if not sif:
        return jsonify({'error': 'Falta N°Sif'}), 400
    
    # Guardar estado temporal en archivo
    pending_file = META_DIR / 'verificacion_pending.json'
    pending = {}
    if pending_file.exists():
        try:
            with open(pending_file, 'r') as f:
                pending = json.load(f)
        except:
            pending = {}
    
    key = f"{sif}|{des_corr}|{kind}"
    pending[key] = {'sif': sif, 'des_corr': des_corr, 'kind': kind, 'marked_at': datetime.now().isoformat()}
    
    with open(pending_file, 'w') as f:
        json.dump(pending, f, indent=2)
    
    return jsonify({'message': 'Fila marcada como pendiente', 'key': key})


@app.route('/api/verify/pending/<kind>/<sif>/<des_corr>', methods=['DELETE'])
def unmark_pending(kind, sif, des_corr):
    """Elimina una marca específica de 'pendiente de revisión'.
    
    URL params: kind=pair|unpaired_ins|unpaired_des, sif, des_corr
    """
    pending_file = META_DIR / 'verificacion_pending.json'
    if not pending_file.exists():
        return jsonify({'message': 'No hay pendientes', 'count': 0})
    
    try:
        with open(pending_file, 'r') as f:
            pending = json.load(f)
    except:
        pending = {}
    
    key = f"{sif}|{des_corr}|{kind}"
    if key in pending:
        del pending[key]
        with open(pending_file, 'w') as f:
            json.dump(pending, f, indent=2)
        return jsonify({'message': 'Pendiente eliminado', 'count': len(pending)})
    
    return jsonify({'message': 'Pendiente no encontrada', 'count': len(pending)})


@app.route('/api/verify/pending', methods=['GET'])
def list_pending():
    """Lista las filas marcadas como pendientes de revisión."""
    pending_file = META_DIR / 'verificacion_pending.json'
    if not pending_file.exists():
        return jsonify({'pending': [], 'count': 0})
    
    try:
        with open(pending_file, 'r') as f:
            pending = json.load(f)
        return jsonify({'pending': list(pending.values()), 'count': len(pending)})
    except:
        return jsonify({'pending': [], 'count': 0})


@app.route('/api/verify/pending', methods=['DELETE'])
def clear_pending():
    """Elimina todas las marcas de pendiente de revisión."""
    pending_file = META_DIR / 'verificacion_pending.json'
    if pending_file.exists():
        pending_file.unlink()
    return jsonify({'message': 'Marcas de pendiente eliminadas', 'count': 0})


@app.route('/api/verify/report.pdf')
def verify_report_pdf():
    """Genera y devuelve el informe PDF de verificación despacho × inspección."""
    if report_pdf is None:
        return jsonify({
            'error': 'reportlab no está disponible en este build; '
                     'no se puede generar el PDF.'
        }), 500
    pending_file = str(META_DIR / 'verificacion_pending.json')
    res = verify_pairs.build_verify_pairs(
        str(DATA_DIR / 'des'), str(DATA_DIR / 'ins'), pending_file
    )
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    out = META_DIR / f'informe_verificacion_{stamp}.pdf'
    try:
        report_pdf.build_report_pdf(res['rows'], str(out), res['totals'])
        return send_file(
            str(out),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f'informe_verificacion_{stamp}.pdf',
        )
    except Exception as e:
        return jsonify({'error': f'No se pudo generar el PDF: {e}'}), 500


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
        
        if ext not in ['des', 'rep', 'ins', 'int']:
            errors.append({'file': filename, 'error': 'Formato no soportado'})
            continue
        
        dest = DATA_DIR / ext / filename
        file.save(str(dest))
        # Marcar como nuevo
        update_file_meta(dest, 'nuevo')
        uploaded.append({'filename': filename, 'type': ext, 'status': 'nuevo'})
    
    return jsonify({
        'uploaded': uploaded,
        'errors': errors,
        'total': len(uploaded)
    })


@app.route('/<file_type>/<path:filename>')
def view_file(file_type, filename):
    """Muestra el contenido raw de un archivo plano (DES/INS/REP/INT)"""
    if file_type not in ['des', 'ins', 'rep', 'int']:
        return jsonify({'error': 'Tipo de archivo no soportado'}), 400
    
    filename = filename.replace('\\', '/')
    filepath = DATA_DIR / file_type / filename
    
    if not filepath.exists():
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    try:
        return send_file(filepath, as_attachment=False)
    except Exception as e:
        return jsonify({'error': f'Error al leer archivo: {str(e)}'}), 500


@app.route('/api/download/<file_type>/<filename>')
def download_file(file_type, filename):
    """Descarga un archivo plano"""
    filepath = DATA_DIR / file_type / filename
    
    if not filepath.exists():
        return jsonify({'error': 'Archivo no encontrado'}), 404
    
    return send_file(filepath, as_attachment=True)


@app.route('/api/export/des/<filename>.xlsx')
def export_des_excel(filename):
    """Exporta archivo DES a Excel"""
    import pandas as pd
    from io import BytesIO
    
    filepath = DATA_DIR / 'des' / filename
    
    if not filepath.exists():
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
    
    filepath = DATA_DIR / 'rep' / filename
    
    if not filepath.exists():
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
    
    filepath = DATA_DIR / 'ins' / filename
    
    if not filepath.exists():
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
    
    filepath = DATA_DIR / 'int' / filename
    
    if not filepath.exists():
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


@app.errorhandler(404)
def not_found(e):
    return jsonify({'error': 'Recurso no encontrado'}), 404


@app.errorhandler(500)
def server_error(e):
    return jsonify({'error': 'Error interno del servidor'}), 500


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
    
    # Copiar archivos de datos si existen
    import shutil
    
    # Copiar sagmod.mdb
    source_mdb = '/home/vichop/Descargas/InstaladorSVD/Instalador SVD/sagmod.mdb'
    if os.path.exists(source_mdb):
        dest_mdb = DATA_DIR / 'sagmod.mdb'
        shutil.copy2(source_mdb, dest_mdb)
    
    
    # Copiar videos
    video_dirs = [
        '/home/vichop/Descargas/InstaladorSVD/Instalador SVD'
    ]

    # Copiar archivos planos si aún no existen
    planos_dir = '/home/vichop/Documentos/SAG/Archivos Planos/Planos 07-12-2026'
    if os.path.exists(planos_dir):
        for ext in ['des', 'rep', 'ins', 'int']:
            target = DATA_DIR / ext
            for f in os.listdir(planos_dir):
                if f.lower().endswith(f'.{ext}'):
                    dest = target / f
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