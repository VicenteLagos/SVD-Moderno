# Base de datos y datos de referencia

## Base de datos local (SQLite)
- **Ubicación**: `.data/svd_auth.db` (creada automáticamente al iniciar `app.py`)
- **Tablas principales**:
  - `users` – `id`, `email`, `password_hash`, `status` (`pending`/`approved`/`rejected`), `created_at`
  - `audit_logs` – `id`, `user_id`, `action`, `timestamp`, `details`
- **Funciones críticas** (`db.py`):
  - `create_user`, `get_user_by_email`, `get_user_by_id`
  - `update_user_status`, `get_pending_users`, `get_approved_users`
  - `hash_password` (bcrypt fallback SHA‑256)
  - `log_action` – registro de actividad

## Referencias centrales (`Turso`)
Los datos maestros ahora tienen Turso como fuente primaria:

| Tabla Turso | Contenido |
|-------------|-----------|
| `ref_plantas` | Plantas operativas (id, código, nombre) |
| `ref_especies` | Especies (id, código, condición, nombre) |
| `ref_paises` | Países/mercados (id, código, nombre) |

Cada categoría se expone mediante `GET /api/ref` y se administra mediante
`POST/PUT/DELETE /api/ref/<categoría>`. Las operaciones CRUD sincronizan
Turso y actualizan el mirror local correspondiente.

## Respaldo local (`db/` subcarpeta)
Los archivos JSON conservan ~188 plantas, ~210 especies y ~224 países como
seed inicial y respaldo offline:

| Archivo | Contenido |
|---------|-----------|
| `plantas.json` | Plantas (código y nombre) |
| `especies.json` | Especies (código, condición y nombre) |
| `paises.json` | Países/mercados (código y nombre) |

`ref_data.py` implementa caché de 120 segundos, fallback a JSON si Turso
no está disponible y sincronización tras altas, modificaciones, borrados,
restauraciones e importaciones.

## Datos por planta (`data/` y `.data/`)
- **`.data/`**: `svd_auth.db`, `inspecciones.json`, `sagmod.mdb` (base Access antigua).
- **`data/`)**: Subdirectorios `des/`, `ins/`, `int/`, `det/`, `rep/`, `txt/` y `planta_XXX` (393+ carpetas, una por cada planta). Cada carpeta contiene los archivos .DES, .INS, etc. ya procesados y organizados por el sistema.

## Historiales
- `~/.svd-history/verify_history.json` – JSON con el historial de pares verificados por el usuario (consultado en `GET /api/verify/history`).

---

*Nota para el agente siguiente*: La BD SQLite es para autenticación local. Las referencias (plantas/especies/países/mercados) tienen Turso como fuente de verdad y los JSON como respaldo. El `.mdb` es una base Access heredada que el `mdb_parser.py` puede leer para obtener resúmenes.