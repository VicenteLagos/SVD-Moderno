import os
import sys
from pathlib import Path
from flask import Flask, render_template, jsonify, send_from_directory

# Asegurar que el backend principal es accesible si se necesita (no requerido aquí)
sys.path.insert(0, str(Path(__file__).parent.parent))

app = Flask(__name__, 
            static_folder='static',
            template_folder='templates')

@app.route('/')
def index():
    return render_template('index.html')

# Redirección a los archivos estáticos del proyecto principal si es necesario
@app.route('/static/<path:filename>')
def static_files(filename):
    return send_from_directory('static', filename)

@app.route('/favicon.ico')
def favicon():
    return send_from_directory(app.root_path, 'favicon.ico', mimetype='image/x-icon')

# Mock APIs para funcionalidad
@app.route('/api/status')
def api_status():
    return jsonify({
        'status': 'online',
        'files': 120,
        'plants': 5
    })

if __name__ == '__main__':
    print("🚀 SVD Moderno (UI Prototipo) en http://localhost:5050")
    app.run(host='127.0.0.1', port=5050, debug=True)