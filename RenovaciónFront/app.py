import os
from flask import Flask, render_template, send_from_directory, jsonify

app = Flask(__name__, 
            static_folder='static',
            template_folder='templates')

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/favicon.ico')
def favicon():
    return send_from_directory(os.path.join(app.root_path, '../'),
                               'favicon.ico', mimetype='image/x-icon')

@app.route('/api/status')
def api_status():
    return jsonify({
        'status': 'online',
        'app': 'FlxApp Prototype',
        'version': '1.0.0-prototype'
    })

if __name__ == '__main__':
    print("🚀 Prototipo FlxApp corriendo en http://localhost:5050")
    app.run(host='127.0.0.1', port=5050, debug=True)