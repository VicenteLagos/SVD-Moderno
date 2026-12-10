"""
Parser para archivos planos .INT (Despachos Interplanta) del Programa Origen SAG
Documento: Manual para Externos del Programa Origen - SAG Chile
Anexo N°5 sección 5.2 - Creación de Archivo Plano – Despachos Interplanta

NOTA: El formato real difiere del manual:
- Manual: Header 13 chars (correlativo 5 + establecimiento 4 + total 4), líneas separadas, 33 chars/pallet, termina con &&
- Real: Header 19 chars (placa 4 + país 4 + fecha 8 + total 3), una sola línea, 26 chars/pallet (folio 10 + cajas 4 + especie 8 + país 4)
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
class INTPallet:
    """Representa un pallet en un despacho interplanta"""
    folio_pallet: str    # pppppppppp (10) = Folio Pallet sin DV
    cajas: int           # cccc (4) = Número de cajas del pallet
    especie: str = ''    # eeeeeeee (8) = Código de Especie
    pais: str = ''       # nnnn (4) = Código de País
    
    def to_dict(self):
        from mdb_parser import get_planta_name
        result = {
            'folio_pallet': self.folio_pallet,
            'cajas': self.cajas
        }
        if self.especie:
            especie_name = get_especie_name(self.especie)
            if especie_name != self.especie:
                result['especie'] = f"{especie_name} ({self.especie})"
            else:
                result['especie'] = self.especie
        if self.pais:
            pais_name = get_pais_name(self.pais)
            if pais_name != self.pais:
                result['pais'] = f"{pais_name} ({self.pais})"
            else:
                result['pais'] = self.pais
        return result


@dataclass
class INTFile:
    """
    Representa un archivo .INT (Despacho Interplanta)
    Nombre: PPPSSSSS.INT (Planta de 3 dígitos + Correlativo de 5 dígitos)
    
    Formato real del archivo (una sola línea sin saltos):
    Header 19 caracteres:
      pppp (4) = Placa del pallet origen
      nnnn (4) = País del pallet origen  
      aaaammdd (8) = Fecha del despacho
      nnn (3) = Total de pallets interplanta (en práctica puede variar)
    
    Datos de pallets (26 caracteres cada uno, concatenados):
      pppppppppp (10) = Folio del Pallet destino
      cccc (4) = Cajas del pallet
      eeeeeeee (8) = Código de Especie
      nnnn (4) = Código de País destino
    """
    placa_origen: str        # 4 dígitos
    pais_origen: str         # 4 dígitos  
    fecha_despacho: str      # aaaammdd (8)
    total_pallets: int       # nnn (3-4)
    pallets: List[INTPallet] = field(default_factory=list)
    planta: str = '000'      # Código de planta de 3 dígitos (extraído del nombre archivo)
    
    @property
    def planta_display(self) -> str:
        """Código de planta de 3 dígitos"""
        return self.planta
    
    def to_dict(self):
        planta_display = get_planta_name(self.planta)
        return {
            'placa_origen': self.placa_origen,
            'pais_origen': self.pais_origen,
            'fecha_despacho': self.fecha_despacho,
            'planta': f"{planta_display} ({self.planta})" if planta_display != self.planta else self.planta,
            'planta_codigo': self.planta,
            'total_pallets': self.total_pallets,
            'pallets': [p.to_dict() for p in self.pallets]
        }


def parse_int_file(filepath: str) -> INTFile:
    """
    Parsea un archivo .INT (Despacho Interplanta) del Programa Origen SAG
    
    El archivo real está en una sola línea sin saltos de línea ni delimitadores.
    Formato observado:
    - Header: 19 chars (placa 4 + país 4 + fecha 8 + total 3)
    - Pallets: bloques de 26 chars (folio 10 + cajas 4 + especie 8 + país 4)
    """
    with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
        content = f.read().strip()
    
    if not content:
        raise ValueError("Archivo .INT vacío o inválido")
    
    # Remover && final si existe (formato manual)
    content = content.rstrip('&').strip()
    
    # Extraer planta del nombre del archivo
    # Usar Path.name para ser compatible con Windows (\) y Linux (/)
    from pathlib import Path
    filename = Path(filepath).name
    match = re.match(r'(\d{3})(\d{5})\.INT', filename, re.IGNORECASE)
    _planta = match.group(1) if match else '000'
    
    # El archivo puede estar en una sola línea o con saltos
    lines = [l.strip().rstrip('\r') for l in content.split('\n') if l.strip()]
    
    if len(lines) == 1:
        # Formato real: todo en una línea
        line = lines[0]
        
        # Parsear header (19 caracteres)
        if len(line) >= 19:
            header = line[:19]
            pallets_data = line[19:]
        else:
            header = line
            pallets_data = ''
        
        # Extraer campos del header
        placa_origen = header[0:4] if len(header) >= 4 else '0000'
        pais_origen = header[4:8] if len(header) >= 8 else '0000'
        fecha_despacho = header[8:16] if len(header) >= 16 else '00000000'
        
        # Total de pallets (3-4 dígitos finales del header)
        total_str = header[15:19] if len(header) >= 19 else header[-4:]
        total_pallets = int(total_str) if total_str.isdigit() else 0
    else:
        # Formato alternativo con líneas (como especifica el manual)
        header = lines[0]
        pallets_data = ''.join(lines[1:])
        
        # Header según manual: correlativo(5) + establecimiento(4) + total(4) = 13
        # Pero intentamos ambos formatos
        if len(header) >= 19:
            placa_origen = header[0:4]
            pais_origen = header[4:8]
            fecha_despacho = header[8:16]
            total_pallets = int(header[15:19]) if header[15:19].isdigit() else len(lines) - 1
        elif len(header) >= 13:
            # Formato manual
            placa_origen = header[0:4]
            pais_origen = header[4:8]
            fecha_despacho = header[8:16] if len(header) >= 16 else '00000000'
            total_pallets = int(header[9:13]) if header[9:13].isdigit() else len(lines) - 1
        else:
            placa_origen = header[:4] if len(header) >= 4 else '0000'
            pais_origen = header[4:8] if len(header) >= 8 else '0000'
            fecha_despacho = header[8:16] if len(header) >= 16 else '00000000'
            total_pallets = len(lines) - 1
    
    int_file = INTFile(
        placa_origen=placa_origen,
        pais_origen=pais_origen,
        fecha_despacho=fecha_despacho,
        total_pallets=total_pallets,
        planta=_planta
    )
    
    # Parsear datos de pallets (26 caracteres cada uno)
    # folio(10) + cajas(4) + especie(8) + pais(4) = 26
    for i in range(0, len(pallets_data), 26):
        chunk = pallets_data[i:i+26]
        if len(chunk) >= 14:  # Mínimo folio + cajas
            folio = chunk[0:10]
            cajas = int(chunk[10:14]) if chunk[10:14].isdigit() else 0
            especie = chunk[14:22] if len(chunk) >= 22 else ''
            pais = chunk[22:26] if len(chunk) >= 26 else ''
            int_file.pallets.append(INTPallet(
                folio_pallet=folio, cajas=cajas, especie=especie, pais=pais
            ))
    
    # Actualizar total_pallets basado en lo parseado si el header no era confiable
    if total_pallets == 0 or total_pallets != len(int_file.pallets):
        int_file.total_pallets = len(int_file.pallets)
    
    return int_file


def int_to_dataframe(int_file: INTFile):
    """Convierte a DataFrame de pandas"""
    import pandas as pd
    
    if not int_file.pallets:
        return pd.DataFrame({
            'Placa Origen': [], 
            'Pais Origen': [], 
            'Folio Pallet': [], 
            'Cajas': [], 
            'Especie': [], 
            'País': [], 
            'Fecha Despacho': []
        })
    
    data = [
        {
            'Placa Origen': int_file.placa_origen,
            'Pais Origen': int_file.pais_origen,
            'Folio Pallet': p.folio_pallet,
            'Cajas': p.cajas,
            'Especie': p.especie or '',
            'País': p.pais or '',
            'Fecha Despacho': int_file.fecha_despacho
        }
        for p in int_file.pallets
    ]
    return pd.DataFrame(data)


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        int_val = parse_int_file(sys.argv[1])
        print(f"Placa Origen: {int_val.placa_origen}")
        print(f"Pais Origen: {int_val.pais_origen}")
        print(f"Fecha Despacho: {int_val.fecha_despacho}")
        print(f"Total Pallets: {int_val.total_pallets}")
        print(f"Pallets parseados: {len(int_val.pallets)}")
        for p in int_val.pallets[:5]:
            print(f"  {p.folio_pallet} | {p.cajas} cajas | esp: {p.especie} | pais: {p.pais}")