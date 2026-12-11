"""
Parser for DET files (anulaciones/despachos anulados).

DET file format:
- Header: correlativo(5) + planta(4) + total(4) = 13 chars
- Folio lines: 10 chars each
- Terminated by &&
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
    """Represents a single cancelled folio from a DET file."""
    def __init__(self, folio_pallet: str, cajas: int = 1):
        self.folio_pallet = folio_pallet.strip()
        self.cajas = cajas
    
    def __repr__(self):
        return f"DETFolio(folio='{self.folio_pallet}', cajas={self.cajas})"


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
        """Convert to dictionary for JSON serialization."""
        return {
            'correlativo': self.correlativo,
            'planta': self.planta,
            'total': self.total,
            'folios': [{'folio_pallet': f.folio_pallet, 'cajas': f.cajas} for f in self.folios]
        }


def _parse_det_content(content: str, filename: str = '') -> DETFile:
    """Parse DET content (already decoded to str) into a DETFile.

    DET format:
    - Header line: correlativo(5 digits) + planta(4 digits) + total(4 digits) = 13 chars
    - Follow-up lines: folio_pallet(10 chars) for each cancelled pallet
    - Terminated by '&&' marker
    """
    if not content:
        return DETFile('', '', 0, [])

    # Find the && terminator
    parts = content.split('&&')
    header_and_folios = parts[0].strip()

    lines = [l for l in header_and_folios.strip().split('\n') if l.strip()]

    if not lines:
        # Try to get planta from filename: PPPCCCCCC.DET
        if len(filename) >= 7:
            planta = filename[:4]
            return DETFile('', planta, 0, [])
        return DETFile('', '', 0, [])

    # Parse header (first line)
    header = lines[0].strip()

    if len(header) >= 13:
        correlativo = header[:5].strip()
        planta = header[5:9].strip()
        total_str = header[9:13].strip()
        total = int(total_str) if total_str.isdigit() else len(lines) - 1
    else:
        correlativo = ''
        planta = ''
        total = len(lines) - 1

    # Try to get planta from filename if not in header
    if not planta and len(filename) >= 7:
        planta = filename[:4]

    # Parse folio lines (remaining lines, 10 chars each)
    folios = []
    for line in lines[1:]:
        line = line.strip()
        if len(line) >= 10:
            folio = line[:10]
            folios.append(DETFolio(folio))

    return DETFile(correlativo, planta, total, folios)


def parse_det_file(path: str) -> DETFile:
    """Parse a DET file and return a DETFile object.

    DET format:
    - Header line: correlativo(5 digits) + planta(4 digits) + total(4 digits) = 13 chars
    - Follow-up lines: folio_pallet(10 chars) for each cancelled pallet
    - Terminated by '&&' marker

    Args:
        path: Path to the DET file

    Returns:
        DETFile object with parsed data
    """
    content = read_flat_file(path)
    return _parse_det_content(content, os.path.basename(path))


def extract_det_planta_code(path: str = '', content: str = None) -> str:
    """Devuelve el código de planta de 3 dígitos de un archivo DET.

    La planta se lee del HEADER del DET (campo de 4 dígitos, cero-a-padding),
    NO del nombre del archivo: los nombres de DET no siguen el patrón
    PPPSSSSS, por lo que extraerla del nombre archiva el archivo en la planta
    equivocada (ej.: folio 0195052901 -> nombre '0195052901.DET' -> '019',
    cuando la planta real del header es 195).

    Args:
        path: ruta del archivo (se lee con BOM-aware si content es None).
        content: contenido ya decodificado (bytes leídos en memoria, p.ej. de una subida).

    Returns:
        Código de planta de 3 dígitos ('195'). Si no se puede determinar,
        cae a la extracción por nombre de archivo (planta_helper).
    """
    if content is None:
        content = read_flat_file(path)
    det = _parse_det_content(content, os.path.basename(path))
    code = (det.planta or '').strip()
    # El campo de planta del header es de 4 dígitos cero-a-padding; el código
    # real es sus últimos 3 dígitos.
    if len(code) >= 3 and code[-3:].isdigit():
        return code[-3:].zfill(3)
    # Fallback: nombre de archivo
    try:
        from parsers.planta_helper import extract_planta_code
    except ImportError:
        from planta_helper import extract_planta_code
    return extract_planta_code(os.path.basename(path))


def det_to_dataframe(det: DETFile):
    """Convert DETFile to a simple dict list for DataFrame creation."""
    return [
        {
            'folio_pallet': f.folio_pallet,
            'cajas': f.cajas
        }
        for f in det.folios
    ]