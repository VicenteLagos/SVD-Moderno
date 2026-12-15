# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Administrativos de oficina en empresas exportadoras de productos agrícolas (confirmado por el usuario: "administrativos, oficina"). Trabajan en navegador de escritorio; la app se despliega como exe de Windows (PyInstaller) y Docker.

## Product Purpose

Gestionar el flujo documental de certificación fitosanitaria para exportación agrícola: subir archivos en lote (.DES despachos, .INS inspecciones, .REP repaletizaciones, .INT interplanta, .DET), que el sistema los organice por planta y tipo, verificar que cada despacho esté emparejado con su inspección, generar reportes y PDFs, dar de baja cadenas consumidas (limpieza con backup y ledger) y consultar referencias (especies, países, plantas). Éxito: lotes de cientos de archivos procesados sin discrepancias sin explicar, y cada estado legible a primera vista.

## Positioning

Pipeline transparente: el usuario sabe en todo momento **qué está haciendo el sistema y cómo lo está haciendo** — requisito declarado por el usuario ("Quiero que sepan que es lo que se hace y cómo lo hace"). Mecanismo propio: operaciones en masa planificadas → vistas en previsualización → aplicadas con backup y ledger auditable (archivos consumidos quedan registrados, nunca desaparecen sin rastro).

## Operating Context

Escritorio, oficina. Flujo diario: subir archivos (hasta 6977+ por lote, con progreso) → organización automática por planta → verificación de pares DES↔INS → generación de PDFs → limpieza periódica (consume cadenas completas) → historial. Herramientas adyacentes: exportación a Excel, tutoriales en video, base de datos referencial (210 especies, 224 países, 188 plantas).

## Capabilities and Constraints

- Flask + Jinja; todo el CSS/JS vive inline en `templates/base.html` y cada vista (sin bundler).
- Bootstrap 5.3, Bootstrap Icons y Chart.js por CDN (requiere internet).
- Formatos fuente: .DES, .INS, .REP, .INT, .DET + base Access (.mdb).
- La limpieza bloquea borrado individual de INS/REP/DET (403); solo cadenas completas vía plan → aplicar, con backup y ledger.
- PDFs generados en el servidor (`report_pdf.py`) — en alcance del rediseño según el usuario ("todo").
- Datos referenciales en `db/*.json`; videos en `static/videos`.

## Brand Commitments

- **Sin compromiso de marca corporativa** (confirmado: "hay libertad para cambiarla, este software no pertenecerá al SAG"). La paleta verde SAG actual no es binding.
- **Nombre de producto: "Folio"** (elegido por el usuario entre Folio/AgroTrace/AgroFolio; el folio es la unidad de trabajo diaria). Se aplica en navbar, title, PDFs y ejecutable. "SAG Track" se retira.
- **Volumen típico: 50–500 archivos/día** → densidad de tabla media (ni ERP puro ni dashboard juguetón).

## Evidence on Hand

README.md (capacidades), `db/*.json` (referencias), `static/videos/`, `.data/sagmod.mdb`. Sin logotipo, sin assets de marca, sin documentación de diseño. No fabricar testimonios ni cifras comerciales.

## Product Principles

1. **Transparencia sobre velocidad:** toda operación muestra qué pasó, por qué y qué quedó pendiente (cadenas consumidas, sospechosos, pendientes INS).
2. **Masa sin miedo:** planificar → previsualizar → aplicar, con backup y ledger; nada se borra sin rastro.
3. **La tabla es el producto:** densidad y escaneabilidad por encima de decoración.
4. **Vocabulario de oficina hispanohablante:** folios, plantas, despachos, inspecciones, cadenas.

## Accessibility & Inclusion

Sin requerimientos específicos confirmados; contraste y teclado a nivel estándar en escritorio.
