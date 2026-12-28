# Estado actual del repositorio Git

## Branch actual: `master` (y muchas feature branches)
## Último commit local: `31471b6 ci: mirror-sync validado (switch MIRROR_TOKEN via env, step-level if)`
## Commits notables (últimos 30):
- `31471b6` mirror-sync validado (env MIRROR_TOKEN)
- `cc412df` mirror-sync usa MIRROR_TOKEN
- `66af8b4` smoke test auth-aware + bcrypt en requirements
- `b7b8692` verificacion de merge + tests de autenticacion
- `2fe5b3f` add audit logging, profile page, and auth fixes
- `0f9735b` Configuración: arregla el buscador de listas
- `b3d8e6b` Limpiar: análisis incremental con caché persistente de folios
- `7a0ccba` Navbar móvil: separa y centra Configuración/Limpiar
- `aa16d85` Navbar móvil: botones Verificar/Generar PDFs/Historial en línea
- `88c19c8` Frontend: iconos Remix Icon + nuevo masthead cobalto
- `4f59e05` Frontend: nueva identidad visual — paleta cobalto + barra tinta
- `9346b34` fix: títulos ilegibles (texto blanco sobre fondo claro)
- `9b9672d` fix: títulos database/anáisis/anulaciones ilegibles
- `5e0e404` fix: título /configuración invisible
- `903f41a` feat: GUI configuración referencia (plantas/especies/países)
- `37739ef` feat: N°Sif muestra 'SIN INS' en despachos sin inspección
- `37cdb4e` feat: replace spinner with progress bar en limpiar modal
- `41d46f9` Fix: agregar campo 'planta' a archivos y corregir acumulación
- `ef69136` Refactor: limpiar código y variables no usadas en upload
- `5361f52` Add folder selection y error type filtering a PDFs
- `a3d9716` ✅ Eliminar endpoint duplicado /api/limpiar/coincidencias
- `09ec1c8` ✅ Implementar funcionalidad Limpiar global y branding SAG Track
- `03a6ae9` ✅ Implementar funcionalidad Limpiar global y branding SAG Track
- `aa450f6` Merge feat/txt-transform-genpdfs: TXT→tipo nativo, PDFs, folios DET
- `c9e4925` feat: historial folios DET en PDFs + botón Generar PDFs

## State limpio vs modified
- Archivos modificados y no staged: `Dockerfile`, `app.py`, `db/plantas.json`, `docker-compose.yml`, `requirements.txt`, `templates/index.html`
- Archivos sin rastrear (`??`): `.data/svd_auth.db`, `.env`, `.env.local`, `app.py.clean_backup`, `app.py.orig_backup`, `auth_middleware.py`, `db/backups/`, `setup_firebase.py`, `templates/login.html.bak`, `templates/login.html.old`, `tests/test_extract.py`

## Branches principales
- `master` – branch principal con los últimos avances.
- Branches `feature/` y `feature/limpiar-global-sag-track`, `feature/verificar-despacho-inspeccion`, `feature/docker-compose`, `feat/windows-installable`, `feat/ci-build-release` y otras.

---

## Estado funcional confirmado el 28/12/2026
- Datos maestros migrados a Turso: 188 plantas, 210 especies y 224 países/mercados.
- `ref_data.py` usa Turso como fuente primaria y `db/*.json` como respaldo/mirror.
- CRUD de `/api/ref/*` sincroniza Turso y mantiene el fallback local.
- `parsers/mdb_parser.py` obtiene nombres de plantas/especies/países desde la fachada central.
- PDF: elimina el pie “Informe generado automáticamente por SVD Modern App”.
- PDF con filtros de errores: excluye secciones REP, INT y DET; sin filtros conserva las secciones completas.
- CRUD Turso probado por API con `cloud: true`; registros de prueba eliminados.
- Próximo objetivo principal: validar el `.exe` real con ventana nativa WebView2, login y enlaces locales.
- `startup.py` ahora controla el arranque: Flask en hilo local + ventana nativa `pywebview`.
- Si no existe WebView2, el arranque mantiene Flask activo y escribe el diagnóstico en `svd.log`.

*Para el agente siguiente: si se requiere continuar trabajo, revisar primero estos cambios y no versionar secretos (.env, .enc, tokens).*