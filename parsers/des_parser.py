"""
Parser para archivos planos .DES (Despachos) del Programa Origen SAG
Documento: Manual para Externos del Programa Origen - SAG Chile
Anexo N°5 sección 5.1 - Creación de Archivo Plano – Despachos
"""
import re
from dataclasses import dataclass, field
from typing import List

# Importar funciones de enriquecimiento de la base de datos
try:
    import sys
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from mdb_parser import get_especie_name, get_pais_name, get_planta_name
except:
    get_especie_name = lambda x: x
    get_pais_name = lambda x: x
    get_planta_name = lambda x: x
@dataclass
class DESPallet:
    """Representa un pallet en un archivo .DES"""
    folio_pallet: str    # pppppppppp (10) = Folio Pallet sin DV
    cajas: int           # cccc (4) = Número de cajas del pallet
    especie: str = ''    # eeeeeeee (8) = Código de Especie (opcional)
    pais: str = ''       # nnnn (4) = Código de País
    
    def to_dict(self):
        result = {
            'folio_pallet': self.folio_pallet,
            'cajas': self.cajas
        }
        if self.especie:
            especie_name = get_especie_name(self.especie)
            result['especie'] = f"{especie_name} ({self.especie})" if especie_name != self.especie else self.especie
        if self.pais:
            pais_name = get_pais_name(self.pais)
            result['pais'] = f"{pais_name} ({self.pais})" if pais_name != self.pais else self.pais
        return result


@dataclass
class DESFile:
    """
    Representa un archivo .DES (Despacho)
    Nombre: PPPSSSSS.DES (Planta de 3 dígitos + Correlativo de 5 dígitos)
    """
    planta: str          # PPP (3)
    correlativo: str     # SSSSS (5)  
    fecha_despacho: str  # aaaammdd (8) - detectada desde header
    total_pallets: int   # nnnn (4)
    mercado: str = ''    # DDD (3) - código de mercado/país destino (header pos 4)
    pallets: List[DESPallet] = field(default_factory=list)
    
    @property
    def tiene_mercado_secundario(self) -> bool:
        """DES files never have secondary market field - always False."""
        return False
    
    @property
    def mercado_sec(self) -> str:
        """DES files never have secondary market field - always empty."""
        return ''
    
    def to_dict(self):
        planta_display = get_planta_name(self.planta)
        result = {
            'planta': f"{planta_display} ({self.planta})" if planta_display != self.planta else self.planta,
            'planta_codigo': self.planta,
            'correlativo': self.correlativo,
            'fecha_despacho': self.fecha_despacho,
            'total_pallets': self.total_pallets,
            'pallets': [p.to_dict() for p in self.pallets]
        }
        if self.mercado:
            mercado_name = get_pais_name(self.mercado)
            result['mercado'] = f"{mercado_name} ({self.mercado})" if mercado_name != self.mercado else self.mercado
            result['mercado_codigo'] = self.mercado
        return result


def parse_des_file(filepath: str) -> DESFile:
    """
    Parsea un archivo .DES del Programa Origen SAG
    Formato flexible adaptado a archivos reales
    """
    with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
        content = f.read()
    
    lines = [l.strip().rstrip('\r') for l in content.strip().split('\n') if l.strip() and l.strip() != '&&']
    
    if not lines:
        raise ValueError("Archivo .DES vacío o inválido")
    
    header = lines[0]
    
    # Analizar nombre del archivo para extraer planta y correlativo
    # Usar Path.name para ser compatible con Windows (\) y Linux (/)
    from pathlib import Path
    filename = Path(filepath).name
    match = re.match(r'(\d{3})(\d{5})\.DES', filename, re.IGNORECASE)
    if match:
        planta = match.group(1)
        correlativo = match.group(2)
    else:
        # Fallback: extraer del header
        planta = header[:3] if len(header) >= 3 else '000'
        correlativo = header[3:8] if len(header) >= 8 else '00000'
    
    # Detectar total de pallets (últimos 4 dígitos del header o contar líneas)
    total_pallets = len(lines) - 1  # Contar líneas de datos
    
    # Detectar fecha: buscar patrón de 8 dígitos válido (aaaammdd)
    fecha_despacho = '00000000'
    date_pattern = r'(20\d{6})'
    for i in range(len(header) - 7):
        substr = header[i:i+8]
        if substr.isdigit() and 2000 <= int(substr[:4]) <= 2099:
            mes = int(substr[4:6])
            dia = int(substr[6:8])
            if 1 <= mes <= 12 and 1 <= dia <= 31:
                fecha_despacho = substr
                break
    
    # Intentar extraer del header si existe
    if len(header) >= 19:
        # Formato: pppp dddd aaaammdd nnnn
        # 0069336202612070020
        total_pallets = int(header[-4:]) if header[-4:].isdigit() else total_pallets
    
    # Mercado/país destino: campo DDD (3 dígitos) justo después de pppp (pos 4).
    # Ej: 0248|330|20261209|0020 -> mercado=330
    mercado = ''
    if len(header) >= 7 and header[4:7].isdigit():
        mercado = header[4:7]

    des = DESFile(
        planta=planta,
        correlativo=correlativo,
        fecha_despacho=fecha_despacho,
        total_pallets=total_pallets,
        mercado=mercado
    )
    
    # Parsear líneas de pallets según el formato real:
    # folio(10) + cajas(4) + especie(8) + país destino(4)
    for line in lines[1:]:
        line = line.strip().rstrip('\r')
        if not line:
            continue

        if len(line) >= 26:
            folio = line[0:10]
            cajas = int(line[10:14]) if line[10:14].isdigit() else 0
            especie = line[14:22].strip()
            pais = line[22:26].strip()
            des.pallets.append(DESPallet(folio_pallet=folio, cajas=cajas, especie=especie, pais=pais))
        elif len(line) >= 22:
            folio = line[0:10]
            cajas = int(line[10:14]) if line[10:14].isdigit() else 0
            especie = line[14:22].strip()
            des.pallets.append(DESPallet(folio_pallet=folio, cajas=cajas, especie=especie))
        elif len(line) >= 14:
            folio = line[0:10]
            cajas = int(line[10:14]) if line[10:14].isdigit() else 0
            des.pallets.append(DESPallet(folio_pallet=folio, cajas=cajas))
    
    return des


def des_to_dataframe(des: DESFile):
    """Convierte a DataFrame de pandas"""
    import pandas as pd
    
    if not des.pallets:
        return pd.DataFrame({'Folio Pallet': [], 'Cajas': [], 'Especie': [], 'País': []})
    
    data = [
        {
            'Folio Pallet': p.folio_pallet,
            'Cajas': p.cajas,
            'Especie': p.especie or '',
            'País': p.pais or ''
        }
        for p in des.pallets
    ]
    return pd.DataFrame(data)


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        des = parse_des_file(sys.argv[1])
        print(f"Planta: {des.planta}")
        print(f"Correlativo: {des.correlativo}")
        print(f"Fecha Despacho: {des.fecha_despacho}")
        print(f"Total Pallets: {des.total_pallets}")
        print(f"Pallets parseados: {len(des.pallets)}")
        for p in des.pallets[:5]:
            print(f"  {p.folio_pallet} | {p.cajas} cajas | esp: {p.especie} | pais: {p.pais}")