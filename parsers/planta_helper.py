"""
Helper para extraer y gestionar el código de planta desde nombres de archivos planos.

Formato de nombre de archivo: PPPSSSSS.ext
- PPP (3 dígitos) = Código de Planta
- SSSSS (5 dígitos) = Número de Solicitud/Correlativo
- ext = Extensión (DES, INS, REP, INT)

Notas de flexibilidad:
- Si el nombre tiene 7 dígitos numéricos iniciales y comienza con '0', 
  es un código de 4 dígitos con cero inicial (0140 → 140, 0690 → 690).
- Si el nombre tiene 8 dígitos numéricos iniciales, es un código de 3 dígitos 
  (025 → 025, 248 → 248).
- '000' siempre se mantiene como '000'.
"""
import re
from pathlib import Path


# Patrón para extraer el bloque de dígitos iniciales del nombre de archivo:
# Captura todos los dígitos consecutivos al inicio del nombre (antes de la extensión)
PLANTA_FILE_RE = re.compile(r'^(\d+)')


def extract_planta_code(filename: str) -> str:
    """Extrae el código de planta desde el nombre del archivo.

    Lógica:
    - Obtiene todos los dígitos consecutivos al inicio del nombre.
    - Si son 8 dígitos: código de 3 dígitos (formato estándar PPP+SSSSS), devolverlos tal cual.
    - Si son 7 dígitos y comienzan con '0': código de 4 dígitos con cero inicial,
      quitar el cero para obtener el código de 3 dígitos (0140 → 140, 0690 → 690).
    - Casos especiales: '000' siempre se mantiene.
    - Fallback: los primeros 3 dígitos si son numéricos.

    Args:
        filename: Nombre del archivo plano (ej: '24800048.DES')

    Returns:
        Código de planta normalizado (3 dígitos).
    """
    clean_name = Path(filename).name.replace(' ', '')
    # Obtener todos los dígitos consecutivos al inicio del nombre
    match = PLANTA_FILE_RE.match(clean_name)
    if not match:
        return '000'

    all_digits = match.group(1)

    # Formato estándar: 8 dígitos = código de 3 dígitos + solicitud de 5 dígitos
    if len(all_digits) == 8:
        return all_digits[:3]

    # Formato extendido: 7 dígitos y comienza con '0' = código de 4 dígitos con cero inicial
    # Ejemplos: 0140014 → 140, 0690069 → 690
    # El código de planta son los primeros 4 dígitos (comenzando con '0'),
    # y al quitar el cero inicial obtenemos los 3 dígitos reales.
    if len(all_digits) == 7 and all_digits.startswith('0'):
        # Special case: if first 3 digits are '000', always maintain '000'
        if all_digits.startswith('000'):
            return '000'
        # Los primeros 4 dígitos son el código de planta 0XXX,
        # al quitar el cero inicial obtenemos XXX (3 dígitos)
        # Ej: 0140014 → all_digits[1:4] = '140'
        #     0690069 → all_digits[1:4] = '690'
        stripped = all_digits[1:4]  # Remove first '0', keep next 3 digits
        if len(stripped) == 3 and stripped.isdigit():
            return stripped
        # Si la normalización no es válida, mantener los primeros 3 dígitos
        return all_digits[:3] if len(all_digits) >= 3 else '000'

    # Fallback: los primeros 3 dígitos si son numéricos
    first3 = all_digits[:3]
    return first3 if first3.isdigit() else '000'


def planta_dirname(planta_code: str) -> str:
    """Devuelve el nombre de directorio para la planta.

    Args:
        planta_code: Código de planta de 3 dígitos

    Returns:
        Nombre de directorio (ej: 'planta_248')
    """
    return f'planta_{planta_code}'


def get_planta_path(base_dir, planta_code: str, file_type: str) -> Path:
    """Devuelve la ruta del directorio para una planta y tipo de archivo.

    Args:
        base_dir: Directorio base de datos
        planta_code: Código de planta de 3 dígitos
        file_type: Tipo de archivo ('des', 'ins', 'rep', 'int')

    Returns:
        Ruta Path del directorio de la planta
    """
    return Path(base_dir) / planta_dirname(planta_code) / file_type.lower()