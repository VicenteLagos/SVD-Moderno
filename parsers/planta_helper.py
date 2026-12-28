"""
Helper para extraer y gestionar el código de planta desde nombres de archivos planos.

Formato de nombre de archivo: PPPSSSSS.ext
- PPP (3 dígitos) = Código de Planta
- SSSSS (5 dígitos) = Número de Solicitud/Correlativo
- ext = Extensión (DES, INS, REP, INT)
"""
import re
from pathlib import Path


# Patrón para extraer código de planta de nombres de archivos:
# Ejemplos:
#   24800048.DES → planta=248
#   33000001.INS → planta=330
#   02500002.REP → planta=025
#   91600001.DES.INS → planta=916 (archivos con doble extensión)
#   26500123 .DES → planta=265 (nombres con espacios)
PLANTA_FILE_RE = re.compile(r'^(\d{3})\d{5,8}')


def extract_planta_code(filename: str) -> str:
    """
    Extrae el código de planta de 3 dígitos desde el nombre del archivo.

    El código de planta son siempre los primeros 3 dígitos numéricos
    del nombre del archivo, independientemente de la cantidad total de dígitos.

    Args:
        filename: Nombre del archivo plano (ej: '24800048.DES')

    Returns:
        Código de planta de 3 dígitos ('248') o '000' si no se puede extraer.
    """
    clean_name = Path(filename).name.replace(' ', '')
    match = PLANTA_FILE_RE.match(clean_name)
    if match:
        return match.group(1)
    # Fallback: si el nombre no sigue el formato estándar, intentar extraer
    # los 3 primeros dígitos si son numéricos
    first3 = clean_name[:3]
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