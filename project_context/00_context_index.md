# Índice de contexto del proyecto SVD Moderno

Bienvenido a la carpeta `project_context`. Aquí encontrarás archivos de documentación diseñados para que cualquier agente posterior pueda comprender rápidamente la arquitectura, el estado actual y los puntos clave del proyecto **SVD Moderno** sin necesidad de leer todo el código desde cero.

## Archivos disponibles

| Archivo | Descripción |
|---------|-------------|
| `00_context_index.md` | Este archivo – índice general. |
| `01_overview.md` | Visión general del proyecto, tecnologías, funcionalidades y flujo. |
| `02_parsers_structure.md` | Estructura de los 8 parsers (`des`, `ins`, `rep`, `int`, `det`, `mdb`, `planta_helper`, `flat_io`) y funciones compartidas. |
| `03_routes_and_endpoints.md` | Todas las rutas Flask (vístas HTML y API `/api/*`), organizadas por categoría. Incluye protección de autenticación. |
| `04_database_and_references.md` | Base de datos SQLite local, JSON de referencia (`plantas.json`, `especies.json`, `paises.json`), datos por planta y histogramas. |
| `05_environment_and_deployment.md` | Variables de entorno (`.env`, `.env.local`), Docker (`Dockerfile`, `docker-compose.yml`), dependencias (`requirements.txt`), scripts auxiliares y notas de desarrollo. |
| `06_git_and_recent_changes.md` | Estado actual del repositorio Git: branch `master`, últimos 30 commits, archivos modificados/no staged, branches feature. |

## Uso rápido

1. **Para entender "qué hace el proyecto"**: comienza por `01_overview.md`.
2. **Para explorar la arquitectura de parsers**: `02_parsers_structure.md`.
3. **Para revisar las API endpoints**: `03_routes_and_endpoints.md`.
4. **Para entender la base de datos y datos maestros**: `04_database_and_references.md`.
5. **Para desplegar o configurar el entorno**: `05_environment_and_deployment.md`.
6. **Para retomar el trabajo Git**: `06_git_and_recent_changes.md`.

## Próximos pasos para un agente

- Revisar `app.py` para el flujo completo de rutas y lógica.
- Explorar `parsers/` para cada tipo de archivo (`DES`, `INS`, `REP`, `INT`, `DET`).
- Probar el sistema con `docker compose up -d --build` o `python3 app.py`.
- Ejecutar la suite de tests: `python -m unittest discover -s tests -t . -v`.

---

*Generado el Mon Dec 28 2026 para facilitar la continuidad del proyecto.*