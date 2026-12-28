# Visión General del proyecto SVD Moderno

## Propósito
Aplicación web **Flask** que facilita la gestión de la documentación sanitaria vegetal (DES, INS, REP, INT) requerida por el Programa Origen del SAG de Chile. Permite la **carga masiva**, **organización automática por planta**, **verificación de pares** (despacho‑inspección) y la generación de **reportes PDF/Excel**.

## Tecnologías principales
- **Python 3.12**
- **Flask** + **Flask‑CORS**
- **SQLite** (usuarios locales) – *futuro libsql_client*
- **Firebase Auth** (opcional, mediante `auth_middleware.py`)
- **pandas**, **openpyxl** (manipulación de datos y exportación Excel)
- **ReportLab** (PDF)
- **Docker** (docker‑compose.yml) – despliegue rápido
- UI con **HTML/CSS/JS** en la carpeta `templates/` y `static/`
- Parsers personalizados para cada tipo de archivo bajo `parsers/`.

## Principales funcionalidades
1. **Autenticación** (registro, login, aprobación admin, sesión Flask).
2. **Carga de archivos** (arrastrar y soltar, carpetas, soporte ZIP/7z/rar).
3. **Organización por planta** y normalización de nombres.
4. **Verificación de pares** entre despachos e inspecciones, con resaltado de inconsistencias.
5. **Reportes**: PDF con colores de estado, exportación a Excel.
6. **Historial de verificaciones** guardado en `~/.svd-history/verify_history.json`.
7. **API REST** completa bajo `/api/*` para operaciones de archivos, referencias y datos.
8. **Modo offline** (si Firebase no está configurado) mediante base SQLite local.
9. **Tests unitarios** en `tests/` y CI configurado en GitHub Actions.

---

*Esta carpeta `project_context` contiene documentación estructurada para que cualquier agente posterior entienda rápidamente el estado y la arquitectura del proyecto.*