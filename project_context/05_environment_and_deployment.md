# Entorno, despliegue y configuración

## Variables de entorno (.env / .env.local)
Archivos `.env` y `.env.local` (mismo contenido base, sobrescriben localmente) definen:

| Variable | Propósito |
|----------|-----------|
| `FIREBASE_API_KEY`, `FIREBASE_AUTH_DOMAIN`, `FIREBASE_DATABASE_URL`, `FIREBASE_PROJECT_ID`, `FIREBASE_STORAGE_BUCKET`, `FIREBASE_MESSAGING_SENDER_ID`, `FIREBASE_APP_ID` | Configuración de Firebase Auth (opcional; si faltan, la app usa solo SQLite local) |
| `SECRET_KEY` | Clave secreta Flask para sesiones |
| `MIRROR_TOKEN` | Token GitHub PAT para el job `mirror-sync` en CI |
| `HAS_MIRROR_TOKEN` | Expuesto por GitHub Actions (no es un .env directo, es secret) |
| `TURSO_URL` | URL LibSQL/HTTPS de la base Turso central |
| `TURSO_TOKEN` | Token Bearer Turso con permiso de lectura/escritura |

## Escritorio Windows nativo
- `startup.py` es el punto de entrada del `.exe`.
- Flask corre en un hilo local sobre `127.0.0.1:5000`.
- `pywebview` abre la ventana nativa y carga `/login` dentro de WebView2.
- El instalador debe incluir `pywebview`, `firebase-admin`, `startup.py`, `auth_middleware.py`, `ref_data.py` y `turso.py`.
- Si WebView2 no está disponible, `startup.py` registra el error en `svd.log`; no abre automáticamente el navegador.
- El instalador debe ejecutar WebView2 Runtime antes de iniciar la aplicación.

## Datos centrales Turso
- Tablas: `ref_plantas`, `ref_especies`, `ref_paises`.
- Cliente: `turso.py` usa la API REST HTTP.
- Fachada: `ref_data.py` mantiene caché y fallback a `db/*.json`.
- Importación inicial realizada desde los tres JSON locales.
- Nunca versionar `.env`, `.env.local`, `.env.enc` ni tokens.

## Docker
Archivos clave:
- **`Dockerfile`** – build base Python, instala `requirements.txt`, copia la app, expone puerto 5000.
- **`docker-compose.yml`** – levanta el contenedor Flask con `docker compose up -d --build`.
- **`build_windows.py`** y **`build.ps1`** – scripts auxiliares para builds Windows.

**Comando recomendado**:
```bash
docker compose up -d --build
# luego: http://localhost:5000
```

## Dependencias (`requirements.txt`)
```
flask>=2.3.0
flask-cors>=4.0.0
access-parser>=0.0.6
pandas>=2.0.0
openpyxl>=3.1.0
werkzeug>=2.3.0
reportlab>=4.0.0
pyrebase4>=4.5.0
python-dotenv>=1.0.0
bcrypt>=4.0.0
py7zr>=0.21.0
rarfile>=4.1.0
```

## Scripts auxiliares
- `scripts/generate_reference_data.py` – genera/actualiza los JSON de referencia (plantas/especies/países).
- `setup_firebase.py` – configura inicial Firebase (ver `auth_middleware.py`).

## Notas de desarrollo
- La app usa `Flask-Session` implícito (sesiones firmadas con `SECRET_KEY`).
- Si Firebase no está configurado (variables vacías), `auth_middleware.py` imprime un warning y la autenticación queda deshabilitada; se accede con el sistema local (SQLite).
- Los archivos subidos se guardan en `imports/` y luego se organizan en `data/des/`, `data/ins/`, etc., por planta.
- `MAX_CONTENT_LENGTH = 500MB` para evitar cargas masivas excesivas.
- Historial guardado en `Path.home() / '.svd-history/verify_history.json'`.