"""
Middleware de autenticación para SVD Moderno
Valida tokens de Firebase ID antes de permitir acceso a las API
Usa firebase_admin (standard) en lugar de pyrebase (sin wheel para Windows).
Soporta: ID tokens de login normal y custom tokens emitidos por el backend.
"""

import os
import functools
import json
from flask import request, jsonify
from pathlib import Path
import firebase_admin
from firebase_admin import auth as firebase_auth
from firebase_admin import credentials


# Cargar service account al importar módulo (se hace en init_firebase())
# Si el archivo secrets/firebase_key.json no existe, las funciones de auth serán no-op.
FIREBASE_CRED_PATH = Path(__file__).parent / 'secrets' / 'firebase_key.json'

# Instancias globales (inicializadas en init_firebase())
firebase_app = None
firebase_auth_instance = None


def init_firebase():
    """Inicializa la instancia de firebase_admin.

    Se llama una vez al iniciar la app (app.py).
    Si el service account no existe, desactiva auth graceful.
    """
    global firebase_app, firebase_auth_instance

    if not FIREBASE_CRED_PATH.is_file():
        print("⚠️  firebase_key.json no encontrado. La autenticación está deshabilitada.")
        firebase_app = None
        firebase_auth_instance = None
        return False

    try:
        firebase_app = firebase_admin.initialize_app(credentials.Certificate(str(FIREBASE_CRED_PATH)))
        firebase_auth_instance = firebase_auth
        print("✅ Firebase Auth inicializado con firebase_admin.")
        return True
    except Exception as e:
        print(f"❌ Error inicializando firebase_admin: {e}")
        firebase_app = None
        firebase_auth_instance = None
        return False


def verify_firebase_token(id_token):
    """
    Verifica un token de Firebase (ID token o custom token).

    Retorna el dict 'user' completo si es válido, None si no.
    Este método interna de firebase_admin.verify_id_token() acepta:
      - ID tokens generados por login email/password o proveedores federados.
      - Custom tokens creados con create_custom_token().

    Los campos útiles del retorno 'user':
        user['uid']           # identificador único del usuario
        user['email']         # email del usuario
        user['email_verified']# booleano
        user['display_name']  # nombre mostrado
    """
    if firebase_auth_instance is None:
        return None

    try:
        # verify_id_token valida la firma, expiración, emisor (aud), etc.
        # Requiere que el token tenga la forma de JWT firmado por Google FI.
        user = firebase_auth_instance.verify_id_token(id_token)
        return user
    except Exception as e:
        # Puedo registrar pero retornar None para que la app siga
        # El mensaje de error ya incluye por qué falló (expirado, firma inválida, etc.)
        print(f"⚠️  Token inválido o expirado: {e}")
        return None


def require_auth(f):
    """
    Decorator para requerir autenticación en una ruta.

    Uso:
        @app.route('/api/protegido')
        @require_auth
        def mi_funcion():
            uid = request.user_uid  # disponible aquí, es el uid string
            ...

    El header esperado: Authorization: Bearer <token>
    Donde <token> puede ser:
      - Un ID token de Firebase (login normal)
      - Un custom token creado por el backend con create_custom_token()
    """

    @functools.wraps(f)
    def decorated_function(*args, **kwargs):
        # Obtener token del header Authorization
        auth_header = request.headers.get('Authorization', '')

        if not auth_header.startswith('Bearer '):
            return jsonify({
                'error': 'Token de autorización requerido',
                'message': 'Agrega "Authorization: Bearer <token>" en los headers'
            }), 401

        id_token = auth_header.replace('Bearer ', '')

        # Verificar token
        user = verify_firebase_token(id_token)

        if not user:
            return jsonify({
                'error': 'Token inválido o expirado',
                'message': 'Inicia sesión nuevamente'
            }), 401

        # Agregar UID y user info al request para uso en la ruta
        request.user_uid = user.get('uid')
        request.user_email = user.get('email')
        request.user_name = user.get('display_name')

        return f(*args, **kwargs)

    return decorated_function


def optional_auth(f):
    """
    Decorator opcional - agrega user_uid si hay token, pero no requiere uno.

    Útil para rutas públicas que pueden beneficiarse de la información del usuario.
    """
    @functools.wraps(f)
    def decorated_function(*args, **kwargs):
        auth_header = request.headers.get('Authorization', '')

        if auth_header.startswith('Bearer '):
            id_token = auth_header.replace('Bearer ', '')
            user = verify_firebase_token(id_token)
            if user:
                request.user_uid = user.get('uid')
                request.user_email = user.get('email')
                request.user_name = user.get('display_name')

        return f(*args, **kwargs)

    return decorated_function


# Alias para compatibilidad con código que importe auth_middleware.auth
auth = firebase_auth_instance
