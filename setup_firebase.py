#!/usr/bin/env python3
"""
Script de configuración de Firebase para SVD Modern App
Genera el archivo .env con las credenciales de Firebase
"""

import os

FIREBASE_EXAMPLE = """# ===========================================
# SVD Modern App - Configuración del Servidor
# ===========================================

# Flask
FLASK_APP=app.py
FLASK_ENV=production

# Servidor
HOST=0.0.0.0
PORT=5000

# Firebase Configuration
# Obtén estos valores desde la consola de Firebase > Project Settings > General
FIREBASE_API_KEY=TU_API_KEY_AQUI
FIREBASE_AUTH_DOMAIN=TU_PROYECTO.firebaseapp.com
FIREBASE_PROJECT_ID=TU_PROYECTO_ID
FIREBASE_STORAGE_BUCKET=TU_PROYECTO.appspot.com
FIREBASE_MESSAGING_SENDER_ID=TU_SENDER_ID
FIREBASE_APP_ID=TU_APP_ID

# Base de datos Access (opcional, para SSH)
# DATABASE_URL=file:///ruta/a/.data/sagmod.mdb

# Opciones de desarrollo
# DEBUG=false
# LOG_LEVEL=INFO

# Dominio del servidor (para CORS y PWA)
SERVER_DOMAIN=http://localhost:5000
"""

def main():
    env_path = '.env'

    if os.path.exists(env_path):
        print(f"⚠️  El archivo {env_path} ya existe.")
        print("    Si deseas reemplazarlo, ejecuta: rm .env && python setup_firebase.py")
        return

    print("=" * 60)
    print("  Configurador de Firebase para SVD Modern App")
    print("=" * 60)
    print()
    print("1. Ve a https://console.firebase.google.com/")
    print("2. Selecciona tu proyecto o crea uno nuevo")
    print("3. En Project Settings (⚙️) > General > Your apps")
    print("4. Copia los valores y pégalos en el archivo .env generado")
    print()

    with open(env_path, 'w') as f:
        f.write(FIREBASE_EXAMPLE)

    print(f"✅ Archivo {env_path} creado!")
    print()
    print("📝 INSTRUCCIONES:")
    print("-" * 40)
    print("1. Edita el archivo .env con tus credenciales de Firebase")
    print("2. Crea usuarios en Firebase Authentication > Users")
    print("3. Reconstruye la imagen: docker-compose build --no-cache")
    print("4. Reinicia el servidor: docker-compose up -d")
    print()
    print("💡 CONSEJO: Usa .env.local para producción real")

if __name__ == "__main__":
    main()
