"""
Parser para archivos DET (anulaciones/despachos anulados).

Formato DET (especificación):
- Nombre: PPPSSSSS.DET
  - PPP   = últimos 3 dígitos del código de la planta
  - SSSSS = número correlativo de la anulación
- Header: SSSSSPPPPNNNN (anchos de campo variables, 12-15 chars)
  - SSSSS(5) = correlativo de la anulación
  - PPPP     = código de la planta (4-5 dígitos, cero-a-padding)
  - NNNN     = número de pallets anulados (3-5 dígitos)
- Líneas de folio: 10 chars (número de folio del pallet anulado)
- Terminado por el marcador '&&'

Los DET se usan para anular pallets ya inspeccionados.
"""
import os

# Try to import from flat_io, fall back to inline if not available
try:
    from parsers.flat_io import read_flat_file
except ImportError:
    def read_flat_file(path: str) -> str:
        with open(path, 'rb') as f:
            raw = f.read()
        if raw.startswith(b'\xff\xfe'):
            return raw[2:].decode('utf-16-le')
        elif raw.startswith(b'\xfe\xff'):
            return raw[2:].decode('utf-16-be')
        elif raw.startswith(b'\xef\xbb\xbf'):
            return raw[3:].decode('utf-8')
        else:
            try:
                return raw.decode('utf-8')
            except UnicodeDecodeError:
                return raw.decode('latin-1')


class DETFolio:
    """Representa un folio de pallet anulado en un archivo DET."""
    def __init__(self, folio_pallet: str):
        self.folio_pallet = folio_pallet.strip()
    
    def __repr__(self):
        return f"DETFolio(folio='{self.folio_pallet}')"


class DETFile:
    """Represents a parsed DET file (anulaciones)."""
    
    def __init__(self, correlativo: str, planta: str, total: int, folios: list):
        self.correlativo = correlativo
        self.planta = planta
        self.total = total
        self.folios = folios  # list of DETFolio objects
    
    @property
    def folio_set(self):
        """Set of all folio pallet codes (for quick lookup)."""
        return {f.folio_pallet for f in self.folios}
    
    def __repr__(self):
        return f"DETFile(correlativo='{self.correlativo}', planta='{self.planta}', total={self.total}, folios={len(self.folios)})"
    
    def to_dict(self):
        """Convierte a dict para serialización JSON."""
        return {
            'correlativo': self.correlativo,
            'planta': self.planta,
            'total': self.total,
            'folios': [f.folio_pallet for f in self.folios]
        }


def _parse_det_content(content: str, filename: str = '') -> DETFile:
    """Parse DET content (already decoded to str) into a DETFile.

    DET format (especificación PPPSSSSS.DET):
    - Nombre: PPPSSSSS.DET → PPP = últimos 3 dígitos de la planta,
      SSSSS = correlativo de la anulación.
    - Header: SSSSS + PPPP + NNNN (anchos de campo variables, 12-15 chars)
    - Líneas: folio_pallet (10 chars) por cada pallet anulado
    - Terminado por el marcador '&&'

    Estrategia de parseo robusta:
    - total  = número REAL de líneas de folio (fuente de verdad)
    - planta = prefijo PPP del nombre de archivo (autoritativo); el
      campo del header es de ancho variable y a veces inconsistente.
    - correlativo = sufijo SSSSS del nombre; si falta, se toma del
      header (primeros 5 chars).
    """
    if not content:
        return DETFile('', '', 0, [])

    # Buscar el marcador de fin &&
    parts = content.split('&&')
    header_and_folios = parts[0]

    lines = [l for l in header_and_folios.strip().split('\n') if l.strip()]

    if not lines:
        return DETFile('', _planta_from_filename(filename), 0, [])

    # Header: primera línea
    header = lines[0].strip()

    # Líneas de folio (10 chars cada una)
    folios = []
    for line in lines[1:]:
        line = line.strip()
        if len(line) >= 10:
            folios.append(DETFolio(line[:10]))

    total = len(folios)

    # Correlativo: dígitos del nombre después de PPP (planta de 3).
    # Solo es válido si el nombre tiene entre 4 y 8 dígitos (PPPSS..SSSSS);
    # si es más largo (nombres basados en folio), se usa el header.
    correlativo = ''
    base = filename[:-4] if filename.lower().endswith('.det') else filename
    base_digits = ''.join(ch for ch in base if ch.isdigit())
    if 4 <= len(base_digits) <= 8:
        correlativo = base_digits[3:]
    elif len(header) >= 5:
        correlativo = header[:5]

    # Planta: PPP del nombre (primeros 3 dígitos), fallback al campo
    # intermedio del header (ancho variable)
    planta = _planta_from_filename(filename)
    if not planta and len(header) > 9:
        # El campo de planta es el tramo entre correlativo(5) y total(N).
        total_len = len(str(total)) if total else 0
        mid = header[5:len(header) - total_len]
        mid_digits = ''.join(ch for ch in mid if ch.isdigit())
        if len(mid_digits) >= 3:
            planta = mid_digits[-3:].zfill(3)

    return DETFile(correlativo, planta, total, folios)


def _planta_from_filename(filename: str) -> str:
    """Extrae el código de planta PPP (3 dígitos) del nombre PPPSSSSS.DET."""
    if not filename:
        return ''
    base = filename[:-4] if filename.lower().endswith('.det') else filename
    digits = ''.join(ch for ch in base if ch.isdigit())
    if len(digits) >= 3 and digits[:3].isdigit():
        return digits[:3]
    return ''


def parse_det_file(path: str) -> DETFile:
    """Parsea un archivo DET y devuelve un objeto DETFile.

    Formato:
    - Nombre: PPPSSSSS.DET (PPP = últimos 3 dígitos de la planta)
    - Header: SSSSSPPPPNNNN (anchos variables)
    - Líneas de folio: 10 chars (folio del pallet anulado)
    - Terminado por '&&'

    Args:
        path: Ruta al archivo DET

    Returns:
        Objeto DETFile con los datos parseados
    """
    content = read_flat_file(path)
    return _parse_det_content(content, os.path.basename(path))


def extract_det_planta_code(path: str = '', content: str = None) -> str:
    """Devuelve el código de planta de 3 dígitos de un archivo DET.

    La planta se lee PRIMARIAMENTE del nombre del archivo (PPPSSSSS.DET),
    donde PPP son los últimos 3 dígitos del código de la planta. El campo
    del HEADER es de ancho variable y puede contener errores o inconsistencias.

    Estrategia:
    1) Nombre del archivo (autoritativo para archivos reales)
    2) Header del archivo como fallback si el nombre no tiene PPPSSSSS

    Args:
        path: ruta del archivo (se lee con BOM-aware si content es None).
        content: contenido ya decodificado (bytes leídos en memoria, p.ej. de una subida).

    Returns:
        Código de planta de 3 dígitos ('195'). Si no se puede determinar,
        cae a la extracción por nombre de archivo genérico (planta_helper).
    """
    # 1) PRIMARIA: el nombre del archivo PPPSSSSS.DET → PPP es la planta
    #    (especificación: PPP = últimos 3 dígitos de la planta)
    code = _planta_from_filename(os.path.basename(path))
    if code:
        return code.zfill(3)

    # 2) SECONDARIA: campo intermedio del header (ancho variable 4-5)
    if content is None:
        content = read_flat_file(path)
    det = _parse_det_content(content, '')
    code = (det.planta or '').strip()
    if len(code) >= 3 and code[-3:].isdigit():
        return code[-3:].zfill(3)

    # 3) FALLBACK: extracción genérica por nombre (planta_helper)
    try:
        from parsers.planta_helper import extract_planta_code
    except ImportError:
        from planta_helper import extract_planta_code
    return extract_planta_code(os.path.basename(path))


def det_to_dataframe(det: DETFile):
    """Convierte DETFile a una lista de dicts simples para DataFrame."""
    return [
        {
            'folio_pallet': f.folio_pallet
        }
        for f in det.folios
    ]