"""
Parser para archivos planos .INS (Solicitud de Inspeccion) del Programa Origen SAG
Documento: Manual para Externos del Programa Origen - SAG Chile
Anexo N°5 seccion 2.1 - Creacion de Archivo Plano para Inspecciones
"""
import re
from dataclasses import dataclass, field
from typing import List

# Importar funciones de enriquecimiento de la base de datos
try:
    import sys
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from mdb_parser import get_especie_name, get_pais_name, get_planta_name, get_mercado_name
except:
    get_especie_name = lambda x: x
    get_pais_name = lambda x: x
    get_planta_name = lambda x: x
    get_mercado_name = lambda x: x


@dataclass
class INSPallet:
    """Representa un pallet en una solicitud de inspeccion"""
    folio_pallet: str    # pppppppppp (10) = Folio Pallet sin DV
    cajas: int           # cccc (4) = Numero de Cajas del Pallet
    
    def to_dict(self):
        result = {
            'folio_pallet': self.folio_pallet,
            'cajas': self.cajas
        }
        return result


@dataclass
class INSFile:
    """
    Representa un archivo .INS (Solicitud de Inspeccion)
    Nombre: PPPSSSSS.INS
    Header: SSSSS (5) + PPPP (4) + EEEEEEEE (8) + DDD (3) + DDD (3) + aaaammdd (8) + nnnn (4) = 35 chars
    """
    solicitud: str          # SSSSS (5)
    codigo_planta: str     # PPPP (4)
    especie: str = ''      # EEEEEEEE (8)
    mercado_pais_1: str = ''  # DDD (3)
    mercado_pais_2: str = ''  # DDD (3)
    fecha_tentativa: str = ''  # aaaammdd (8)
    total_pallets: int = 0
    pallets: List[INSPallet] = field(default_factory=list)
    
    @property
    def planta(self) -> str:
        """Codigo de planta de 3 digitos (extrae los 3 primeros del codigo de 4 digitos)"""
        # El codigo_planta puede ser de 3 o 4 digitos
        # Si es 4 digitos, extraer los 3 significativos (ej: '0101' -> '101')
        if len(self.codigo_planta) == 4:
            return self.codigo_planta[1:]  # Skip leading zero
        return self.codigo_planta
    
    @property
    def tiene_mercado_secundario(self) -> bool:
        """Returns True if mercado_pais_2 is not '000' (secondary market present)."""
        return self.mercado_pais_2 != '000'
    
    @property
    def mercado_sec(self) -> str:
        """Returns the secondary market code, or empty string if not present."""
        return self.mercado_pais_2 if self.tiene_mercado_secundario else ''
    
    def to_dict(self):
        planta_display = get_planta_name(self.planta)
        especie_display = get_especie_name(self.especie) if self.especie else ''
        mercado1_display = get_mercado_name(self.mercado_pais_1) if self.mercado_pais_1 else ''
        
        result = {
            'solicitud': self.solicitud,
            'planta': f"{planta_display} ({self.planta})" if planta_display != self.planta and self.planta else self.planta,
            'planta_codigo': self.planta,
            'especie': f"{especie_display} ({self.especie})" if especie_display != self.especie and self.especie else self.especie,
            'mercado_pais_1': f"{mercado1_display} ({self.mercado_pais_1})" if mercado1_display != self.mercado_pais_1 and self.mercado_pais_1 else self.mercado_pais_1,
            'mercado_pais_2': f"{get_mercado_name(self.mercado_pais_2) if self.mercado_pais_2 else ''}",
            'fecha_tentativa': self.fecha_tentativa,
            'total_pallets': self.total_pallets,
            'pallets': [p.to_dict() for p in self.pallets]
        }
        return result


def _detect_encoding(filepath: str) -> str:
    """Detecta el encoding del archivo según BOM o heurística."""
    with open(filepath, 'rb') as f:
        raw = f.read(4)
    
    # Check BOM
    if raw.startswith(b'\xff\xfe\x00\x00'):
        return 'utf-32-le'
    elif raw.startswith(b'\xff\xfe'):
        return 'utf-16-le'
    elif raw.startswith(b'\x00\x00\xfe\xff'):
        return 'utf-32-be'
    elif raw.startswith(b'\xfe\xff'):
        return 'utf-16-be'
    
    # Try UTF-16-LE without BOM (common for SAG files)
    # Check if file is mostly ASCII or UTF-16
    try:
        with open(filepath, 'rb') as f:
            sample = f.read(200)
        # UTF-16-LE will have null bytes at even positions for ASCII chars
        if len(sample) >= 2:
            null_count = sum(1 for i in range(0, len(sample)-1, 2) if sample[i+1] == 0)
            if null_count > len(sample) // 4:
                return 'utf-16-le'
    except:
        pass
    
    return 'utf-8'


def parse_ins_file(filepath: str) -> INSFile:
    """
    Parsea un archivo .INS del Programa Origen SAG
    Formato flexible adaptado a archivos reales, soporta UTF-8 y UTF-16
    """
    # Detect encoding and read content
    encoding = _detect_encoding(filepath)
    
    with open(filepath, 'r', encoding=encoding, errors='replace') as f:
        content = f.read()
    
    lines = [l.strip().rstrip('\r') for l in content.strip().split('\n') if l.strip() and l.strip() != '&&']
    
    if not lines:
        raise ValueError("Archivo .INS vacio")
    
    header = lines[0].lstrip('\ufeff')  # Remove BOM if present
    
    # Analizar nombre del archivo para extraer planta y solicitud
    # Usar Path.name para ser compatible con Windows (\) y Linux (/)
    from pathlib import Path
    filename = Path(filepath).name
    match = re.match(r'(\d{3})(\d{5})\.INS', filename, re.IGNORECASE)
    if match:
        solicitud = match.group(2)
        codigo_planta = match.group(1)  # 3-digit plant code (from filename)
    else:
        # Extract from header: SSSSS(5) + PPPP(4) + ...
        solicitud = header[:5] if len(header) >= 5 else '00000'
        codigo_planta = header[5:9] if len(header) >= 9 else '0000'  # 4-digit plant, pad with 0
    
    # Detectar total de pallets del header final (últimos 4 dígitos del header)
    # También se puede leer del conteo de pallets
    total_pallets = len(lines) - 1
    
    # Detectar fecha: buscar patron de 8 digitos (aaaammdd) al final del header
    fecha_tentativa = '00000000'
    # La fecha está en posiciones 23-30
    if len(header) >= 31:
        fecha_candidate = header[23:31]
        if fecha_candidate.isdigit():
            mes = int(fecha_candidate[4:6])
            dia = int(fecha_candidate[6:8])
            if 2000 <= int(fecha_candidate[:4]) <= 2099 and 1 <= mes <= 12 and 1 <= dia <= 31:
                fecha_tentativa = fecha_candidate
    
    # Extraer especie (posiciones 9-16, 8 dígitos)
    especie = ''
    if len(header) >= 17:
        especie = header[9:17]
    
    # Extraer mercados (posiciones 17-22, 3 dígitos cada uno)
    mercado_pais_1 = ''
    mercado_pais_2 = '000'
    if len(header) >= 23:
        mercado_pais_1 = header[17:20]
        mercado_pais_2 = header[20:23]
    
    # Create INSFile object
    ins = INSFile(
        solicitud=solicitud,
        codigo_planta=codigo_planta,
        especie=especie,
        mercado_pais_1=mercado_pais_1,
        mercado_pais_2=mercado_pais_2,
        fecha_tentativa=fecha_tentativa,
        total_pallets=total_pallets
    )
    
    # Parsear pallets (lineas posteriores)
    for line in lines[1:]:
        line = line.strip().rstrip('\r')
        if len(line) >= 14:
            folio = line[0:10]
            cajas = int(line[10:14]) if line[10:14].isdigit() else 0
            ins.pallets.append(INSPallet(folio_pallet=folio, cajas=cajas))
        elif len(line) >= 10:
            ins.pallets.append(INSPallet(folio_pallet=line[0:10], cajas=0))
    
    return ins


def ins_to_dataframe(ins: INSFile):
    """Convierte a DataFrame de pandas"""
    import pandas as pd
    
    if not ins.pallets:
        return pd.DataFrame({'Solicitud': [], 'Planta': [], 'Folio Pallet': [], 'Cajas': [], 'Especie': [], 'Destino': [], 'Fecha Tentativa': []})
    
    data = [
        {
            'Solicitud': ins.solicitud,
            'Planta': ins.planta,
            'Folio Pallet': p.folio_pallet,
            'Cajas': p.cajas,
            'Especie': ins.especie,
            'Destino': ins.mercado_pais_1,
            'Fecha Tentativa': ins.fecha_tentativa
        }
        for p in ins.pallets
    ]
    return pd.DataFrame(data)


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        ins = parse_ins_file(sys.argv[1])
        print(f"Solicitud: {ins.solicitud}")
        print(f"Planta: {ins.planta}")
        print(f"Especie: {ins.especie}")
        print(f"Destino: {ins.mercado_pais_1}")
        print(f"Fecha Tentativa: {ins.fecha_tentativa}")
        print(f"Total Pallets: {ins.total_pallets}")
        print(f"Pallets parseados: {len(ins.pallets)}")
        for p in ins.pallets[:5]:
            print(f"  {p.folio_pallet} | {p.cajas} cajas")