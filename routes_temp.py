from werkzeug.utils import secure_filename
import shutil

# ... (Existing routes up to line 210) ...

@app.route('/api/organize', methods=['POST'])
def organize_files():
    count = 0
    for f in IMPORT_DIR.iterdir():
        if f.is_file():
            ext = f.suffix.lower().replace('.', '')
            if ext in ['des', 'rep', 'ins']:
                dest = DATA_DIR / ext / f.name
                shutil.move(str(f), str(dest))
                count += 1
    return jsonify({'message': f'Organizados {count} archivos'})

@app.route('/api/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({'error': 'No file'}), 400
    file = request.files['file']
    filename = secure_filename(file.filename)
    ext = filename.split('.')[-1].lower()
    if ext not in ['des', 'rep', 'ins']:
        return jsonify({'error': 'Formato no soportado'}), 400
    dest = DATA_DIR / ext / filename
    file.save(str(dest))
    return jsonify({'message': 'Archivo subido y organizado'})

@app.route('/api/files')
def list_files():
    files = {'des': [], 'rep': [], 'ins': []}
    for ext in files.keys():
        for f in (DATA_DIR / ext).glob(f'*.{ext}'):
            files[ext].append({'name': f.name, 'path': str(f.relative_to(BASE_DIR))})
    return jsonify(files)
