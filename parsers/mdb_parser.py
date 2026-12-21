"""
Parser nativo robusto para bases de datos .MDB de Access (Linux/Fedora compatible)
"""
from dataclasses import dataclass, field
from typing import List, Dict, Optional
import os
import json
from access_parser import AccessParser


# Cargar datos de referencia desde archivos JSON individuales
def _load_especies():
    """Carga datos de especies desde archivo JSON"""
    ref_path = os.path.join(os.path.dirname(__file__), '..', 'db', 'especies.json')
    if os.path.exists(ref_path):
        with open(ref_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            # Convertir al formato esperado (codigo, nombre)
            return [{'codigo': e.get('codigo_especie', ''), 'nombre': e.get('nombre_especie', '')} for e in data]
    return []


def _load_paises():
    """Carga datos de países desde archivo JSON"""
    ref_path = os.path.join(os.path.dirname(__file__), '..', 'db', 'paises.json')
    if os.path.exists(ref_path):
        with open(ref_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            # Convertir al formato esperado (cod_pais, nombre_pais)
            return [{'codigo': p.get('cod_pais', ''), 'nombre': p.get('nombre_pais', '')} for p in data]
    return []


def _load_plantas():
    """Carga datos de plantas desde archivo JSON"""
    ref_path = os.path.join(os.path.dirname(__file__), '..', 'db', 'plantas.json')
    if os.path.exists(ref_path):
        with open(ref_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            # Convertir al formato esperado (codigo_planta, nombre_planta)
            return [{'codigo': p.get('codigo_planta', ''), 'nombre': p.get('nombre_planta', '')} for p in data]
    return []


def _load_mercados():
    """Carga datos de mercados desde archivo JSON (países como mercados)"""
    # Mercados se cargan desde paises.json ya que tienen el mismo formato de códigos
    return _load_paises()


_ESPECIES = None
_PAISES = None
_PLANTAS = None
_MERCADOS = None


def _get_especies():
    global _ESPECIES
    if _ESPECIES is None:
        _ESPECIES = _load_especies()
    return _ESPECIES


def _get_paises():
    global _PAISES
    if _PAISES is None:
        _PAISES = _load_paises()
    return _PAISES


def _get_plantas():
    global _PLANTAS
    if _PLANTAS is None:
        _PLANTAS = _load_plantas()
    return _PLANTAS


def _get_mercados():
    global _MERCADOS
    if _MERCADOS is None:
        _MERCADOS = _load_mercados()
    return _MERCADOS


def reload_ref_data():
    """Invalida la caché de datos de referencia (JSON de db/).

    Llamarla tras escribir en plantas.json / especies.json / paises.json
    para que las próximas consultas recarguen los archivos sin reiniciar
    la app (reportes, verificaciones y PDFs verán los cambios al instante).
    """
    global _ESPECIES, _PAISES, _PLANTAS, _MERCADOS
    _ESPECIES = None
    _PAISES = None
    _PLANTAS = None
    _MERCADOS = None


def get_especie_name(codigo):
    """Obtiene el nombre de especie por código"""
    especies = _get_especies()
    for esp in especies:
        if esp.get('codigo') == codigo:
            return esp.get('nombre', codigo)
    return codigo


def get_pais_name(codigo):
    """Obtiene el nombre del país por código"""
    # Buscar en especies primero (usado como país)
    especies = _get_especies()
    for esp in especies:
        if esp.get('codigo') == codigo:
            return esp.get('nombre', codigo)
    # Buscar en paises
    paises = _get_paises()
    for pais in paises:
        if pais.get('codigo') == codigo:
            return pais.get('nombre', codigo)
    return codigo


def get_mercado_name(codigo):
    """Obtiene el nombre del mercado/país por código"""
    mercados = _get_mercados()
    for m in mercados:
        if m.get('codigo') == codigo:
            return m.get('nombre', codigo)
    return codigo


def get_planta_name(codigo):
    """Obtiene el nombre de la planta por código"""
    plantas = _get_plantas()
    for p in plantas:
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
            return _get_especies()
        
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
            return _get_plantas()
        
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
            return _get_mercados()
        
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
    db_path = '.data/sagmod.mdb'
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