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
        filename: Original filename (used as fallback hint)
        
    Returns:
        One of: 'des', 'ins', 'rep', 'int', 'det', or '' (unknown)
    """
    if not text or len(text) < 13:
        return ''
    
    # Get first non-empty line
    lines = [l for l in text.strip().split('\n') if l.strip()]
    if not lines:
        return ''
    
    header = lines[0].strip()
    
    # Check for DET (anulaciones) - terminated by &&
    if '&&' in text:
        return 'det'
    
    # Check DET header pattern: correlativo(5) + planta(4) + total(4) = 13 chars
    # DET folio lines are 10 chars: folio(10)
    if len(header) >= 13:
        # Check if it looks like a DET header
        first_part = header[:13]
        if (len(first_part) == 13 and 
            first_part[:5].isdigit() and  # correlativo
            first_part[5:9].isdigit() and  # planta
            first_part[9:13].isdigit()):  # total
            # Check if rest of header is folio lines (10 chars each)
            remaining = header[13:]
            if not remaining or all(len(l) == 10 for l in remaining.split() if l):
                return 'det'
    
    # Check for INS header: 35 chars
    # solicitud(5) + planta(4) + especie(8) + mercado_pais_1(3) + mercado_pais_2(3) + date(8) + total(4)
    if len(header) >= 35:
        first_35 = header[:35]
        if (len(first_35) == 35 and
            first_35[:5].isdigit() and  # solicitud
            first_35[5:9].isdigit() and  # planta
            first_35[9:17].isalpha() and  # especie (letters)
            first_35[17:20].isdigit() and  # mercado_pais_1
            first_35[20:23].isdigit() and  # mercado_pais_2
            first_35[23:31].isdigit() and  # date
            first_35[31:].isdigit()):  # total
            return 'ins'
    
    # Check for DES header: 19 chars
    if len(header) >= 19:
        first_19 = header[:19]
        if (len(first_19) == 19 and
            first_19[:4].isdigit() and  # planta
            first_19[4:7].isdigit() and  # mercado
            first_19[7:15].isdigit() and  # date
            first_19[15:].isdigit()):  # total
            return 'des'
    
    # Check for REP header: 22 chars typically
    if len(header) >= 22:
        first_22 = header[:22]
        if (first_22[:5].isdigit() and  # correlativo
            first_22[5:9].isdigit()):  # planta
            return 'rep'
    
    # Check filename extension as last resort
    ext = os.path.splitext(filename)[1].lower().replace('.', '')
    if ext in ['des', 'ins', 'rep', 'int', 'det']:
        return ext
    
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