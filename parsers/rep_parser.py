"""
Parser para archivos planos .REP (Repaletización) del Programa Origen SAG
Documento: Manual para Externos del Programa Origen - SAG Chile
Anexo N°5 sección 3 - Creación de Archivo Plano – Repaletizaje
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
class REPEntry:
    """Representa una operación en el archivo .REP"""
    marca: str                # A (Agregar), M (Modificar), E (Eliminar)
    solicitud: str            # SSSSS (5) = Número Solicitud Inspección
    folio_pallet: str         # pppppppppp (10) = Folio Pallet
    cajas: int = 0           # cccc (4) = Número de cajas
    especie: str = ''        # eeeeeeee (8) = Código de Especie
    mercado_pais: str = ''   # LLL (3) = Código de País / Mercado
    fecha_inspeccion: str = ''  # FFFFFFFF (8) = Fecha AAAAMMDD
    
    @property
    def operacion_texto(self) -> str:
        ops = {'A': 'Agregar', 'M': 'Modificar', 'E': 'Eliminar (Anular)'}
        return ops.get(self.marca.upper(), self.marca)
    
    def to_dict(self):
        from mdb_parser import get_especie_name, get_mercado_name
        result = {
            'tipo': self.operacion_texto,
            'marca': self.marca,
            'solicitud': self.solicitud,
            'folio_pallet': self.folio_pallet,
            'cajas': self.cajas,
            'especie': self.especie or ''
        }
        # Enriquecer especie con nombre completo
        if self.especie:
            try:
                especie_name = get_especie_name(self.especie)
                result['especie'] = f"{especie_name} ({self.especie})" if especie_name != self.especie else self.especie
            except:
                pass
        
        # Enriquecer mercado_pais con nombre completo
        if self.mercado_pais:
            try:
                mercado_name = get_mercado_name(self.mercado_pais)
                result['mercado_pais'] = f"{mercado_name} ({self.mercado_pais})" if mercado_name != self.mercado_pais else self.mercado_pais
            except:
                pass
        
        return result


@dataclass
class REPFile:
    """
    Representa un archivo .REP (Repaletización)
    Nombre: PPPSSSSS.REP
    Header: PPPP (4) + NNNN (4) = 8 chars
    """
    codigo_planta: str         # PPPP (4)
    total_pallets: int        # NNNN (4)
    correlativo: str = ''     # SSSSS (5) desde nombre archivo
    operaciones: List[REPEntry] = field(default_factory=list)
    
    @property
    def planta(self) -> str:
        """Código de planta de 3 dígitos"""
        return self.codigo_planta[1:] if len(self.codigo_planta) >= 3 else self.codigo_planta
    
    def to_dict(self):
        planta_display = get_planta_name(self.planta)
        entradas = [o.to_dict() for o in self.operaciones if o.marca.upper() in ('A', 'M')]
        salidas = [o.to_dict() for o in self.operaciones if o.marca.upper() == 'E']
        return {
            'codigo_planta': self.codigo_planta,
            'planta': self.planta,
            'total_pallets': self.total_pallets,
            'correlativo': self.correlativo,
            'entradas': entradas,
            'salidas': salidas,
            'total_entrada': len(entradas),
            'total_salida': len(salidas)
        }


def parse_rep_file(filepath: str) -> REPFile:
    """
    Parsea un archivo .REP del Programa Origen SAG
    Formato flexible adaptado a archivos reales
    """
    with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
        content = f.read()
    
    lines = [l.strip().rstrip('\r') for l in content.strip().split('\n') if l.strip() and l.strip() != '&&']
    
    if not lines:
        raise ValueError("Archivo .REP vacío")
    
    header = lines[0]
    
    # Analizar nombre del archivo para extraer planta y correlativo
    # Usar Path.name para ser compatible con Windows (\) y Linux (/)
    from pathlib import Path
    filename = Path(filepath).name
    match = re.match(r'(\d{3})(\d{5})\.REP', filename, re.IGNORECASE)
    if match:
        planta = match.group(1)
        correlativo = match.group(2)
    else:
        planta = header[:3] if len(header) >= 3 else '000'
        correlativo = header[3:8] if len(header) >= 8 else '00000'
    
    # Header: 8 caracteres - PPPP + NNNN
    if len(header) >= 8:
        codigo_planta = header[0:4]
        total_pallets = int(header[4:8])
    else:
        codigo_planta = header[:4] if len(header) >= 4 else '0000'
        total_pallets = 0
    
    rep = REPFile(
        codigo_planta=codigo_planta,
        total_pallets=total_pallets,
        correlativo=correlativo
    )
    
    # Parsear operaciones
    for line in lines[1:]:
        line = line.strip().rstrip('\r')
        if not line:
            continue
        
        marca = line[0]  # A, M o E
        
        # Formato para Eliminación (E): E + SSSSS + Folio (15-16 chars)
        if marca == 'E' and len(line) <= 18:
            rep.operaciones.append(REPEntry(
                marca=marca,
                solicitud=line[1:6] if len(line) >= 6 else '',
                folio_pallet=line[6:16] if len(line) >= 16 else line[1:],
                cajas=0, especie='', mercado_pais='', fecha_inspeccion=''
            ))
        # Formato para Agregar/Modificar: M + SSSSS + Folio + Cajas + Especie + Pais + Fecha
        elif len(line) >= 30:
            entry = REPEntry(
                marca=marca,
                solicitud=line[1:6],
                folio_pallet=line[6:16],
                cajas=int(line[16:20]) if line[16:20].isdigit() else 0,
                especie=line[20:28] if len(line) >= 28 else '',
                mercado_pais=line[28:31] if len(line) >= 31 else '',
                fecha_inspeccion=line[31:39] if len(line) >= 39 else ''
            )
            rep.operaciones.append(entry)
        # Formato corto de Agregar/Modificar
        elif len(line) >= 16:
            entry = REPEntry(
                marca=marca,
                solicitud=line[1:6],
                folio_pallet=line[6:16],
                cajas=int(line[16:20]) if len(line) >= 20 and line[16:20].isdigit() else 0
            )
            rep.operaciones.append(entry)
    
    return rep


def rep_to_dataframe(rep: REPFile):
    """Convierte a DataFrame de pandas"""
    import pandas as pd
    
    if not rep.operaciones:
        return pd.DataFrame({'Operación': [], 'Solicitud': [], 'Folio Pallet': [], 'Cajas': [], 'Especie': [], 'Mercado': [], 'Fecha Inspección': []})
    
    data = []
    for op in rep.operaciones:
        data.append({
            'Operación': op.operacion_texto,
            'Solicitud': op.solicitud,
            'Folio Pallet': op.folio_pallet,
            'Cajas': op.cajas,
            'Especie': op.especie or '',
            'Mercado': op.mercado_pais or '',
            'Fecha Inspección': op.fecha_inspeccion or ''
        })
    return pd.DataFrame(data)


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        rep = parse_rep_file(sys.argv[1])
        print(f"Planta: {rep.planta}")
        print(f"Total Pallets: {rep.total_pallets}")
        print(f"Operaciones: {len(rep.operaciones)}")
        for op in rep.operaciones[:5]:
            print(f"  {op.operacion_texto} | Sol: {op.solicitud} | Folio: {op.folio_pallet} | {op.cajas} cajas")