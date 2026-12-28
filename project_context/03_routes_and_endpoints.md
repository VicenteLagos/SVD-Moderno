# Rutas de la API y vistas (archivo `app.py`)

El proyecto define un amplio conjunto de rutas bajo Flask. Se diferencian entre:
- **Vistas (HTML)**: rutas `/`, `/login`, `/register`, `/logout`, `/admin/approve/<uid>`, y páginas temáticas (`/despachos`, `/reportes`, `/instalaciones`, `/database`, `/videos`, `/analisis`, `/interplanta`, `/anulaciones`, `/configuracion`, `/perfil`).

- **API REST** (`/api/*`): rutas agrupadas por funcionalidad.

## Categorías de rutas API

### Carga y subida
- `POST /api/upload` – subida de archivo individual
- `POST /api/upload/multiple` – subida múltiple
- `POST /api/upload/folder` – subir carpeta completa
- `POST /api/upload/zip` – subir ZIP (heredado)
- `POST /api/files` – listar archivos registrados
- `POST /api/file/mark` – marcar un folio como analizado/ok/error
- `POST /api/file/delete` / `DELETE /api/files/delete-all` – eliminar archivos

### Verificación de pares
- `GET /api/verify/pairs` – devuelve el estado actual de pares a verificar
- `POST /api/verify/pairs` – procesa la verificación (inspección vs despacho)
- `GET /api/verify/pairs/<plant_code>` – obtiene pares por planta
- `POST /api/verify/generate-pdfs` – genera PDFs de verificación
- `GET /api/verify/report.pdf` – descarga reporte PDF general
- `GET /api/verify/plant/<plant_code>.pdf` – PDF por planta
- `GET /api/verify/history` – historial de verificaciones
- `POST /api/verify/history/clear` – limpiar historial

### Exportación
- `GET /api/export/des/<filename>.xlsx` – exportar despachos a Excel
- `GET /api/export/rep/<filename>.xlsx` – exportar repaletizaciones
- `GET /api/export/ins/<filename>.xlsx` – exportar inspecciones
- `GET /api/export/int/<filename>.xlsx` – exportar interplantas

### Base de datos de referencias
- `GET /api/database/table/<table_name>` – listar tablas de referencia (plantas/especies/países)
- `GET /api/database/metadata` – metadatos de la BD
- `POST /api/ref/<col>/import` – importar datos de referencia
- `POST /api/ref/<col>/<int:idx>` (PUT/DELETE) – editar/borrar fila de referencia
- `GET /api/ref/download` – descargar backup de referencias
- `POST /api/ref/restore` – restaurar backup

### Configuración y migración
- `POST /api/migrate/plant-structure` – migrar estructura de carpetas por planta
- `GET /api/limpiar/analizar` – análisis global de limpieza
- `POST /api/limpiar/coincidencias` – procesar coincidencias de limpieza
- `GET /api/status` – estado de la aplicación

### Videos
- `GET /api/videos` – listar videos tutoriales
- `GET /api/video/<path:filename>` – servir video

### Rutas auxiliares
- `POST /api/update` – actualización de datos
- `GET /favicon.ico` – favicon

---

*Para el agente siguiente: la mayoría de las rutas están decoradas con `@require_login` (sesión Flask) o `@optional_auth` (token Firebase). La protección se ve en `auth_middleware.py`.*