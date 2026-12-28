# Estructura de los parsers (directorios `parsers/`)

El proyecto incluye 8 parsers principales, cada uno con su archivo `.py` y funciones asociadas. Todos ellos se importan en `app.py` y siguen un patrón común: `parse_<tipo>(archivo)` → devuelve un *DataFrame* y metadatos.

| Parser | Tipo de archivo | Funciones clave |
|--------|-----------------|-----------------|
| **des_parser** | `.DES` (Despacho sanitario) | `parse_des_file`, `des_to_dataframe` |
| **ins_parser** | `.INS` (Solicitud de inspección) | `parse_ins_file`, `ins_to_dataframe` |
| **rep_parser** | `.REP` (Repaletización) | `parse_rep_file`, `rep_to_dataframe` |
| **int_parser** | `.INT` (Despacho interplanta) | `parse_int_file`, `int_to_dataframe` |
| **det_parser** | `.DET` (Despacho interplanta / Detalle) | `parse_det_file`, `det_to_dataframe`, `extract_det_planta_code` |
| **mdb_parser** | Acceso a Base de datos `.mdb` | `MDBParser`, `get_database_summary`, `reload_ref_data` |
| **planta_helper** | Helper de nombres/planta | `extract_planta_code`, `planta_dirname`, `PLANTA_FILE_RE` |
| **flat_io** | Detectar y leer contenido genérico | `detect_content_type`, `read_flat_file`, `detect_flat_type`, `txt_to_native_name` |

## Funciones compartidas (plantas, especies, países)
- `extract_planta_code(ruta_archivo)` → obtiene el código de planta.
- `planta_dirname(código)` → nombre de carpeta `planta_XXX`.
- `PLANTA_FILE_RE` → expresión regular para validar referencias de planta.
- `detect_content_type(filepath)` → detecta automáticamente el tipo (DES/INS/REP/INT/DET/TXT) por la extensión o contenido.
- `txt_to_native_name(linea)` → convierte líneas planas al nombre nativo (formato del Programa Origen).

## Uso típico en `app.py`
```python
from parsers.des_parser import parse_des_file, des_to_dataframe
from parsers.ins_parser import parse_ins_file, ins_to_dataframe
...
dataframes = {
    'des': parse_des_file(archivo),
    'ins': parse_ins_file(archivo),
}
```

---

*Para el agente siguiente: los parsers son el corazón de la extracción de datos. Cada uno espera un formato específico del Programa Origen-SAG.*