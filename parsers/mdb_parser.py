"""
Parser nativo robusto para bases de datos .MDB de Access (Linux/Fedora compatible)
"""
from dataclasses import dataclass, field
from typing import List, Dict, Optional
import os
import json
from access_parser import AccessParser


# Cargar datos de referencia desde JSON
def _load_reference_data():
    """Carga datos de referencia desde archivo JSON"""
    ref_path = os.path.join(os.path.dirname(__file__), '..', 'db', 'reference_data.json')
    if os.path.exists(ref_path):
        with open(ref_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {
        'especies': [],
        'paises': [],
        'plantas': [],
        'mercados': []
    }


_REFERENCE_DATA = None


def _get_reference_data():
    global _REFERENCE_DATA
    if _REFERENCE_DATA is None:
        _REFERENCE_DATA = _load_reference_data()
    return _REFERENCE_DATA


def get_especie_name(codigo):
    """Obtiene el nombre de especie por código"""
    ref = _get_reference_data()
    for esp in ref.get('especies', []):
        if esp.get('codigo') == codigo:
            return esp.get('nombre', codigo)
    return codigo


def get_pais_name(codigo):
    """Obtiene el nombre del país por código"""
    ref = _get_reference_data()
    # Buscar en especies primero (usado como país)
    for esp in ref.get('especies', []):
        if esp.get('codigo') == codigo:
            return esp.get('nombre', codigo)
    # Buscar en paises
    for pais in ref.get('paises', []):
        if pais.get('codigo') == codigo:
            return pais.get('nombre', codigo)
    return codigo


def get_mercado_name(codigo):
    """Obtiene el nombre del mercado/país por código"""
    ref = _get_reference_data()
    for m in ref.get('mercados', []):
        if m.get('codigo') == codigo:
            return m.get('nombre', codigo)
    return codigo


def get_planta_name(codigo):
    """Obtiene el nombre de la planta por código"""
    ref = _get_reference_data()
    for p in ref.get('plantas', []):
        if p.get('codigo') == codigo:
            return p.get('nombre', codigo)
    return codigo


@dataclass
class DatabaseTable:
    name: str
    records: List[dict] = field(default_factory=list)


class MDBParser:
    def __init__(self, filepath: str):
        self.filepath = filepath
        self.db = None
        self.tables_data = {}
        self._load_db()

    def _load_db(self):
        try:
            self.db = AccessParser(self.filepath)
            for table_name in self.db.catalog:
                if not table_name.startswith('MSys'):
                    try:
                        table = self.db.parse_table(table_name)
                        records = []
                        for row in table:
                            # row puede ser un dict o una lista/tupla de valores
                            if isinstance(row, dict):
                                row_dict = {str(k): (str(v) if v is not None else '') for k, v in row.items()}
                                records.append(row_dict)
                            elif isinstance(row, (list, tuple)):
                                # Si es tupla, crear keys genéricas
                                row_dict = {f"Col_{i}": (str(v) if v is not None else '') for i, v in enumerate(row)}
                                records.append(row_dict)
                        self.tables_data[table_name] = records
                    except Exception as e:
                        # Fallback por si la tabla viene como lista de valores planos
                        try:
                            records = []
                            table = self.db.parse_table(table_name)
                            for row in table:
                                if isinstance(row, (list, tuple)):
                                    records.append({f"Val_{i}": str(v) for i, v in enumerate(row)})
                            if records:
                                self.tables_data[table_name] = records
                        except Exception as inner_e:
                            pass
        except Exception as e:
            print(f"Error cargando DB: {e}")

    def get_tables_list(self) -> List[str]:
        return list(self.tables_data.keys())

    def get_table(self, table_name: str) -> DatabaseTable:
        records = self.tables_data.get(table_name, [])
        return DatabaseTable(name=table_name, records=records)

    def get_especies(self) -> List[Dict]:
        """Obtiene la lista de especies con nombres desglosados"""
        records = self.tables_data.get('GESPECIE', [])
        
        if not records:
            # Usar datos de referencia cuando la tabla está vacía
            ref = _get_reference_data()
            return ref.get('especies', [])
        
        # Transformar registros a formato legible
        result = []
        for r in records:
            item = {
                'codigo': r.get('ES_COD_ESP', r.get('codigo', '')),
                'nombre': r.get('ES_NOM_ESP', r.get('nombre', ''))
            }
            if 'nombre_cientifico' in r:
                item['nombre_cientifico'] = r['nombre_cientifico']
            result.append(item)
        return result

    def get_plantas(self) -> List[Dict]:
        """Obtiene la lista de plantas con nombres desglosados"""
        records = self.tables_data.get('GPLANTAS', [])
        
        if not records:
            # Usar datos de referencia cuando la tabla está vacía
            ref = _get_reference_data()
            return ref.get('plantas', [])
        
        # Transformar registros a formato legible
        result = []
        for r in records:
            item = {
                'codigo': r.get('PL_NUM_PLA', r.get('codigo', '')),
                'nombre': r.get('PL_NOMBRE', r.get('nombre', ''))
            }
            result.append(item)
        return result

    def get_mercados(self) -> List[Dict]:
        """Obtiene la lista de mercados/destinos con nombres desglosados"""
        records = self.tables_data.get('GDESTINO', [])
        
        if not records:
            # Usar datos de referencia cuando la tabla está vacía
            ref = _get_reference_data()
            return ref.get('mercados', [])
        
        # Transformar registros a formato legible
        result = []
        for r in records:
            item = {
                'codigo': r.get('DE_MERCADO', r.get('DE_CODIGO', r.get('codigo', ''))),
                'nombre': r.get('DE_NOM_MER', r.get('DE_NOM_MEG', r.get('nombre', '')))
            }
            result.append(item)
        return result


def get_database_summary(filepath: str) -> dict:
    mdb = MDBParser(filepath)
    tables = mdb.get_tables_list()
    
    summary = {
        'filepath': filepath,
        'tables': [],
        'total_records': 0,
        'especies': mdb.get_especies(),
        'plantas': mdb.get_plantas(),
        'mercados': mdb.get_mercados()
    }
    
    for table_name in tables:
        records_count = len(mdb.get_table(table_name).records)
        summary['tables'].append({
            'name': table_name,
            'records': records_count
        })
        summary['total_records'] += records_count
        
    return summary


def enrich_pallet_info(especie_codigo='', pais_codigo=''):
    """Enriquece información de pallet con nombres legibles"""
    result = {}
    
    if especie_codigo:
        nombre = get_especie_name(especie_codigo)
        if nombre != especie_codigo:
            result['especie'] = f"{nombre} ({especie_codigo})"
        else:
            result['especie_codigo'] = especie_codigo
    
    if pais_codigo:
        nombre = get_pais_name(pais_codigo)
        if nombre != pais_codigo:
            result['pais'] = f"{nombre} ({pais_codigo})"
        else:
            result['pais_codigo'] = pais_codigo
    
    return result


if __name__ == '__main__':
    db_path = 'db/sagmod.mdb'
    if os.path.exists(db_path):
        print("=== Database Summary ===")
        summary = get_database_summary(db_path)
        print(f"File: {summary['filepath']}")
        print(f"Tables: {len(summary['tables'])}")
        print(f"Total records: {summary['total_records']}")
        print(f"\nEspecies: {len(summary['especies'])}")
        for esp in summary['especies']:
            print(f"  {esp.get('codigo')}: {esp.get('nombre')}")
        print(f"\nPlantas: {len(summary['plantas'])}")
        for p in summary['plantas']:
            print(f"  {p.get('codigo')}: {p.get('nombre')}")
        print(f"\nMercados: {len(summary['mercados'])}")
        for m in summary['mercados']:
            print(f"  {m.get('codigo')}: {m.get('nombre')}")