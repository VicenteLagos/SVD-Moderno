"""
I/O utilities for flat files (DES, INS, REP, INT, DET, TXT).

Provides BOM-aware reading and content-type detection that works by file content,
not by extension (handles .txt files that should be .INS, .DET files renamed to .TXT, etc.).
"""
import os

# BOM markers for different encodings
BOM_UTF8 = b'\xef\xbb\xbf'
BOM_UTF16_LE = b'\xff\xfe'
BOM_UTF16_BE = b'\xfe\xff'


def read_flat_file(path: str) -> str:
    """Read a flat file, handling UTF-8, UTF-16 LE/BE with optional BOM.
    
    Detects encoding from BOM or assumes UTF-8 if no BOM is present.
    
    Args:
        path: Path to the flat file
        
    Returns:
        File contents as a string (decoded)
    """
    with open(path, 'rb') as f:
        raw = f.read()
    
    if not raw:
        return ''
    
    # Check BOM and decode accordingly
    if raw.startswith(BOM_UTF16_BE):
        # UTF-16 BE with BOM - skip BOM
        return raw[2:].decode('utf-16-be')
    elif raw.startswith(BOM_UTF16_LE):
        # UTF-16 LE with BOM - skip BOM
        return raw[2:].decode('utf-16-le')
    elif raw.startswith(BOM_UTF8):
        # UTF-8 with BOM - skip BOM
        return raw[3:].decode('utf-8')
    else:
        # No BOM - try UTF-8, fall back to Latin-1
        try:
            return raw.decode('utf-8')
        except UnicodeDecodeError:
            return raw.decode('latin-1')


def detect_content_type(text: str, filename: str = '') -> str:
    """Detect the content type of a flat file by examining its header.
    
    Detection logic (based on header structure):
    - DES: 19 chars header (plant(4) + mercado(3) + date(8) + total(4))
    - INS: 35 chars header (solicitud(5) + planta(4) + especie(8) + mercado_pais_1(3) + mercado_pais_2(3) + date(8) + total(4))
    - REP: 22 chars header (correlativo(5) + planta(4) + operacion(3) + total(4) + ?)
    - INT: varies, check for interplant markers
    - DET: 13 chars header (correlativo(5) + planta(4) + total(4)), folio lines, terminated by &&
    
    Args:
        text: The decoded file content
        filename: Original filename (used as fallback hint and for explicit type)
        
    Returns:
        One of: 'des', 'ins', 'rep', 'int', 'det', or '' (unknown)
    """
    if not text or len(text) < 13:
        return ''
    
    # 1) Check filename extension FIRST - use explicit type from name if present
    ext = os.path.splitext(filename)[1].lower().replace('.', '')
    if ext in ['des', 'ins', 'rep', 'int', 'det']:
        return ext
    
    # Get first non-empty line
    lines = [l for l in text.strip().split('\n') if l.strip()]
    if not lines:
        return ''
    
    header = lines[0].strip()
    
    # 2) Check for INS header FIRST (35 chars) - before && check since INS can have && at end
    # solicitud(5) + planta(4) + especie(8) + mercado_pais_1(3) + mercado_pais_2(3) + date(8) + total(4)
    if len(header) >= 35:
        first_35 = header[:35]
        if (len(first_35) == 35 and
            first_35[:5].isdigit() and  # solicitud
            first_35[5:9].isdigit() and  # planta
            (first_35[9:17].isalpha() or first_35[9:17].isdigit()) and  # especie (letters or digits)
            first_35[17:20].isdigit() and  # mercado_pais_1
            first_35[20:23].isdigit() and  # mercado_pais_2
            first_35[23:31].isdigit() and  # date
            first_35[31:].isdigit()):  # total
            return 'ins'
    
    # 3) Check for DES header: 19 chars - before && check since DES can have && at end
    # planta(4) + mercado(3) + date(8) + total(4)
    if len(header) >= 19:
        first_19 = header[:19]
        if (len(first_19) == 19 and
            first_19[:4].isdigit() and  # planta
            first_19[4:7].isdigit() and  # mercado
            first_19[7:15].isdigit() and  # date
            first_19[15:].isdigit()):  # total
            return 'des'
    
    # 4) Check for DET header pattern: correlativo(5) + planta(4) + total(4) = 13 chars
    # DET folio lines are 10 chars: folio(10)
    if len(header) >= 13:
        first_13 = header[:13]
        if (len(first_13) == 13 and 
            first_13[:5].isdigit() and  # correlativo
            first_13[5:9].isdigit() and  # planta
            first_13[9:13].isdigit()):  # total
            # Check if rest of header is folio lines (10 chars each) or empty
            remaining = header[13:]
            if not remaining or all(len(l) == 10 for l in remaining.split() if l):
                return 'det'
    
    # 5) Check for DET (anulaciones) - terminated by && (fallback)
    if '&&' in text:
        return 'det'
    
    # 6) Check for REP header: 22 chars typically
    if len(header) >= 22:
        first_22 = header[:22]
        if (first_22[:5].isdigit() and  # correlativo
            first_22[5:9].isdigit()):  # planta
            return 'rep'
    
    # Check filename stem patterns
    name = os.path.basename(filename).lower()
    if 'ins' in name:
        return 'ins'
    if 'des' in name:
        return 'des'
    if 'rep' in name:
        return 'rep'
    if 'int' in name:
        return 'int'
    
    return ''


def detect_flat_type(content: str, filename: str = '') -> str:
    """Detecta el tipo real (des/ins/rep/int/det) de un archivo plano.

    Diferente de detect_content_type (que solo mira el header), esta función
    prioriza:
      1. Token de tipo en el nombre: '07700010.DES.txt' -> des.
      2. Huellas de header/contenido (longitud del prefijo numérico y forma
         de los datos), lo que permite clasificar TXT planos como
         '10100014.txt' -> rep (header 8 dígitos + entradas con prefijo E/M/A).

    Reglas de huella (prefijo numérico del cuerpo, sin contar '&&'):
      - >=31 dígitos y con fecha 20xxxxxx -> ins
      -  19 dígitos y con fecha           -> des
      -  13 dígitos: folios de 10        -> det; folios largos/con fecha -> int
      -   8 dígitos y entradas E/M/A     -> rep; con fecha              -> des

    Devuelve 'des', 'ins', 'rep', 'int', 'det' o '' (no determinable).
    """
    import re as _re

    # 1) Token explícito en el nombre (antes o después del .txt)
    m = _re.search(r'\.(ins|des|rep|int|det)(\.txt)?$', filename, _re.IGNORECASE)
    if m:
        return m.group(1).lower()

    if not content or not content.strip():
        return ''

    # Cuerpo hasta el marcador de fin
    body = content.split('&&')[0].strip()
    if not body:
        return ''

    # Prefijo numérico (funciona si el header va en su línea o pegado a los datos)
    m_head = _re.match(r'^(\d+)', body)
    hlen = len(m_head.group(1)) if m_head else 0

    # Entradas con prefijo de letra (E/M/A): huella fuerte de REP
    prefixed = _re.findall(r'(?<!\d)[EMA]\d{4,}', body)
    has_date = bool(_re.search(r'20\d{6}', body))
    folios = [f for f in _re.findall(r'\d{5,}', body[hlen:]) if len(f) <= 30]

    if hlen >= 31:
        return 'ins' if has_date else ''
    if hlen == 19:
        return 'des' if has_date else ''
    if hlen == 13:
        # DET: folios de 10 dígitos | INT: folios largos, suelen llevar fecha
        if folios and all(len(f) == 10 for f in folios):
            return 'det'
        if has_date or (folios and all(len(f) >= 14 for f in folios)):
            return 'int'
        return 'det'
    if hlen == 8:
        if prefixed:
            return 'rep'
        if has_date:
            return 'des'
    return ''


def txt_to_native_name(filename: str, type_: str) -> str:
    """Calcula el nombre nativo de un .txt: '07700010.DES.txt' -> '07700010.DES',
    '10100014.txt' -> '10100014.REP' (extensión mayúscula)."""
    import re as _re
    base = _re.sub(r'\.txt$', '', filename, flags=_re.IGNORECASE)
    m = _re.search(r'\.(INS|DES|REP|INT|DET)$', base, _re.IGNORECASE)
    if m:
        if m.group(1).lower() == type_.lower():
            return base[:m.start()] + '.' + type_.upper()
        base = base[:m.start()]  # el nombre decía otro tipo; se gana el detectado
    return base + '.' + type_.upper()


def load_flat_file(path: str) -> tuple:
    """Load a flat file and return (content, detected_type).
    
    Args:
        path: Path to the flat file
        
    Returns:
        Tuple of (decoded_content, content_type)
    """
    content = read_flat_file(path)
    content_type = detect_content_type(content, os.path.basename(path))
    return content, content_type