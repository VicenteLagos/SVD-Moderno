# SVD Moderno - Software de Gestión Sanitaria Vegetal

Aplicación web moderna para el **Programa Origen** del SAG (Chile) - Certificación Fitosanitaria de Productos Agrícolas de Exportación.

## Características

- ✅ Interpretación de archivos planos .DES (Despachos)
- ✅ Interpretación de archivos planos .INS (Solicitud de Inspección)
- ✅ Interpretación de archivos planos .REP (Repaletización)
- ✅ Interpretación de archivos planos .INT (Despachos Interplanta)
- ✅ Acceso a base de datos Microsoft Access .MDB (Linux compatible)
- ✅ Reproducción de videos .AVI
- ✅ Interfaz web responsive con Bootstrap 5
- ✅ Subida múltiple de archivos
- ✅ Exportación a Excel

## Estructura del Proyecto

```
svd-modern-app/
├── app.py                      # Aplicación Flask principal
├── requirements.txt            # Dependencias Python
├── README.md                   # Este archivo
├── parsers/                    # Parsers para archivos planos
│   ├── des_parser.py          # Parser DES (Despachos)
│   ├── ins_parser.py          # Parser INS (Solicitud Inspección)
│   ├── rep_parser.py          # Parser REP (Repaletización)
│   ├── int_parser.py          # Parser INT (Despachos Interplanta)
│   └── mdb_parser.py          # Parser MDB (Base de datos)
├── templates/                  # Plantillas HTML
│   ├── base.html              # Plantilla base
│   ├── index.html             # Página principal
│   ├── despachos.html         # Gestión de despachos
│   ├── interplanta.html       # Gestión de interplanta
│   ├── reportes.html          # Gestión de reportes
│   ├── instalaciones.html     # Gestión de instalaciones
│   ├── database.html          # Visualización base de datos
│   ├── videos.html            # Reproductor de videos
│   └── analisis.html          # Análisis de datos
├── data/                      # Archivos de datos organizados
│   ├── des/                   # Archivos .DES
│   ├── rep/                   # Archivos .REP
│   ├── ins/                   # Archivos .INS
│   ├── int/                   # Archivos .INT
│   └── sagmod.mdb             # Base de datos Access
└── static/                    # Recursos estáticos
    └── videos/                # Videos tutoriales
```

## Formato de Archivos Planos

### Archivo .DES (Despachos)
- **Nombre:** `PPPSSSSS.DES` (Planta 3 dígitos + Correlativo 5 dígitos)
- **Header:** Placa(4) + País(4) + Fecha(8) + Total(4) = 19 caracteres

### Archivo .INS (Solicitud de Inspección)
- **Nombre:** `PPPSSSSS.INS`
- **Header:** Solicitud(5) + Planta(4) + Especie(8) + País(3) + País(3) + Fecha(8) + Total(4) = 35-39 caracteres

### Archivo .REP (Repaletización)
- **Nombre:** `PPPSSSSS.REP`
- **Header:** Planta(4) + Total(4) = 8 caracteres
- **Operaciones:** A (Agregar), M (Modificar), E (Eliminar)

### Archivo .INT (Despachos Interplanta)
- **Nombre:** `PPPSSSSS.INT`
- **Header:** Placa(4) + País(3) + Fecha(8) + Total(4) = 19 caracteres
- **Línea data:** Folio(10) + Cajas(4) + Especie(8) + País(4) = 26 caracteres

## API Endpoints

| Endpoint | Método | Descripción |
|----------|--------|-------------|
| `/` | GET | Página principal |
| `/api/status` | GET | Estado de la API |
| `/api/files` | GET | Lista de archivos planos |
| `/api/des/<path>` | GET | Detalles de archivo DES |
| `/api/ins/<path>` | GET | Detalles de archivo INS |
| `/api/rep/<path>` | GET | Detalles de archivo REP |
| `/api/int/<path>` | GET | Detalles de archivo INT |
| `/api/database/metadata` | GET | Metadatos de base de datos |
| `/api/database/table/<name>` | GET | Registros de tabla |
| `/api/videos` | GET | Lista de videos |
| `/api/video/<path>` | GET | Streaming de video |
| `/api/upload` | POST | Subir archivo individual |
| `/api/upload/multiple` | POST | Subir múltiples archivos |
| `/api/organize` | POST | Organizar archivos de /imports |
| `/api/download/<type>/<name>` | GET | Descargar archivo |
| `/api/export/des/<name>.xlsx` | GET | Exportar DES a Excel |
| `/api/export/ins/<name>.xlsx` | GET | Exportar INS a Excel |
| `/api/export/rep/<name>.xlsx` | GET | Exportar REP a Excel |
| `/api/export/int/<name>.xlsx` | GET | Exportar INT a Excel |

## Paginas Web

| Página | URL | Descripción |
|--------|-----|-------------|
| Inicio | `/` | Panel de control principal |
| Despachos | `/despachos` | Gestión de archivos .DES |
| Interplanta | `/interplanta` | Gestión de archivos .INT |
| Reportes | `/reportes` | Reportes del sistema |
| Instalaciones | `/instalaciones` | Gestión de instalaciones |
| Base de Datos | `/database` | Visualización de tablas MDB |
| Videos | `/videos` | Reproductor de tutoriales |
| Análisis | `/analisis` | Análisis y estadísticas |

## Instalación

### Con Docker Compose (recomendado)

Requiere [Docker](https://docs.docker.com/get-docker/) con la extensión Compose.

```bash
# Construir y levantar el servidor (queda en segundo plano)
docker compose up -d --build

# Parar el servidor (los datos subidos se conservan en ./data)
docker compose down

# Ver logs en vivo
docker compose logs -f svd-app
```

El servidor queda disponible para toda la red local en `http://localhost:5000`.
Los directorios `data/`, `imports/` y `static/videos/` se montan como volúmenes,
así que los archivos subidos desde la web persisten en el host.

### Sin Docker

```bash
# Instalar dependencias
pip install -r requirements.txt

# Ejecutar la aplicación
python3 app.py

# Acceder desde: http://localhost:5000
```

### Windows (App instalable)

Se entrega un ejecutable `svd-modern-app.exe` que puedes descargar e instalar como cualquier aplicación de Windows.

#### Requisitos previos

- Windows 10 o superior
- [Microsoft Visual C++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe) (si no está instalado)

#### Instalación rápida

1. Descarga el archivo `svd-modern-app.zip` desde la sección Releases
2. Descomprime en una carpeta, por ejemplo `C:\Program Files\SVD Modern App`
3. Ejecuta `svd-modern-app.exe` - se abrirá automáticamente en tu navegador
4. (Opcional) Crea un acceso directo en el escritorio o el menú Inicio

#### Desde el código fuente

```powershell
# Ejecutar en PowerShell (ejecución de scripts permitida)
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
.\build.ps1
```

Este generará `dist\svd-modern-app.exe` el cual puedes distribuir e instalar.

### Auto-actualización automática

La aplicación incluye un sistema de auto-updater que revisa **GitHub Releases** al iniciar:

- **Si hay nueva versión**: abre automáticamente la página de Releases en tu navegador
- **Para actualizar**: descarga el nuevo `.exe` y reemplaza el anterior
- **Sin conexión**: la app funciona normalmente si no puede contactar a GitHub

#### Generar y subir la Release (automático con GitHub Actions)

Este repo incluye un workflow (`.github/workflows/build-windows.yml`) que **compila el .exe en una máquina de Windows** de GitHub y crea la release automáticamente.

1. Crea un tag que empiece por `v` y súbelo:
   ```bash
   git tag v1.1.0
   git push origin v1.1.0
   ```
2. GitHub Actions compila el ejecutable real (Windows) y crea la release `v1.1.0` con el asset `svd-modern-app-win64.zip`.
3. La app detectará automáticamente la nueva versión al iniciar.

> **Nota:** El auto-updater usa `https://github.com/VicenteLagos/SVD-Moderno/releases/latest`. El build se hace en `windows-latest` por lo que **no** es necesario compilar en Windows localmente; `build.ps1` / `build_windows.py` siguen disponibles si quieres hacerlo a mano.

## Dependencias

- Flask >= 2.3.0
- Flask-CORS >= 4.0.0
- access-parser >= 0.0.6
- pandas >= 2.0.0
- openpyxl >= 3.1.0
- werkzeug >= 2.3.0

## Notas

- Los archivos .DES, .INS, .REP, .INT deben seguir el formato especificado en el **Anexo N°5** del Manual SAG
- La base de datos `sagmod.mdb` es una plantilla que se puebla importando archivos planos
- Los videos deben estar en formato .AVI con compresión RLE (vida baja resolución)

## Créditos

Desarrollado conforme al **Manual para Externos del Programa Origen - SAG Chile**