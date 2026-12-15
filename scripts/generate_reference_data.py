"""Genera db/especies.json, db/paises.json y db/plantas.json desde .data/sagmod.mdb usando access_parser.

Uso: python scripts/generate_reference_data.py [path_to_mdb]
Salida: db/especies.json, db/paises.json, db/plantas.json
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from access_parser import AccessParser


def colnames(table):
    return [v.col_name_str for v in table.columns.values() if hasattr(v, 'col_name_str')]


def rows_by_key(parsed, key):
    """parsed = {col: [val...]} -> [{col: val, ...}]"""
    n = min((len(v) for v in parsed.values()), default=0)
    out = []
    for i in range(n):
        row = {}
        for k, v in parsed.items():
            if i < len(v):
                val = v[i]
                if val is None:
                    val = ''
                elif isinstance(val, float) and val.is_integer():
                    val = int(val)
                row[k] = val
        out.append(row)
    return out


def s(v):
    """Str para clave: quita sufijo .0 si aplica, sin padding forzado."""
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def main(mdb_path):
    db = AccessParser(mdb_path)
    names = set(db.catalog.keys())

    species_list = []
    plantas_list = []
    paises_list = []
    seen_mercados = set()
    
    # --- ESPECIES (GESPECIE: ES_COD_ESP / ES_NOM_ESP / ES_VIG_INS) ---
    if 'GESPECIE' in names:
        parsed = db.get_table('GESPECIE').parse()
        for row in rows_by_key(parsed, 'ES_COD_ESP'):
            codigo = s(row.get('ES_COD_ESP'))
            nombre = str(row.get('ES_NOM_ESP', '')).strip()
            condicion = str(row.get('ES_VIG_INS', '')).strip()
            if codigo:
                species_list.append({
                    'codigo_especie': codigo,
                    'nombre_especie': nombre,
                    'condicion_especie': condicion
                })

    # --- PLANTAS (GPLANTAS: PL_NUM_PLA / PL_NOMBRE) ---
    if 'GPLANTAS' in names:
        parsed = db.get_table('GPLANTAS').parse()
        for row in rows_by_key(parsed, 'PL_NUM_PLA'):
            codigo = s(row.get('PL_NUM_PLA'))
            nombre = str(row.get('PL_NOMBRE', '')).strip()
            if codigo:
                plantas_list.append({
                    'codigo_planta': codigo,
                    'nombre_planta': nombre
                })

    # --- MERCADOS Y PAISES (GDESTINO) ---
    if 'GDESTINO' in names:
        parsed = db.get_table('GDESTINO').parse()
        for row in rows_by_key(parsed, 'DE_MERCADO'):
            mercado = s(row.get('DE_MERCADO'))
            destino = s(row.get('DE_DESTINO'))
            nom_mer = str(row.get('DE_NOM_MER', '')).strip()
            nom_pai = str(row.get('DE_NOM_PAI', '')).strip()

            # Add mercado
            if mercado and mercado not in seen_mercados:
                seen_mercados.add(mercado)
                paises_list.append({
                    'cod_pais': mercado,
                    'nombre_pais': nom_mer or mercado
                })

            # Add destino as mercado/pais
            if destino and destino not in seen_mercados:
                seen_mercados.add(destino)
                nombre_pais = nom_pai or nom_mer or destino
                paises_list.append({
                    'cod_pais': destino,
                    'nombre_pais': nombre_pais
                })
                
                # Add 4-digit alias
                padded = destino.zfill(4) if destino.isdigit() else None
                if padded and padded != destino and padded not in seen_mercados:
                    seen_mercados.add(padded)
                    paises_list.append({
                        'cod_pais': padded,
                        'nombre_pais': nombre_pais
                    })

    # Sort lists
    species_list.sort(key=lambda x: x['codigo_especie'])
    plantas_list.sort(key=lambda x: int(x['codigo_planta']) if x['codigo_planta'].isdigit() else 0)
    paises_list.sort(key=lambda x: x['cod_pais'])

    # Create db directory if needed
    db_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'db')
    os.makedirs(db_dir, exist_ok=True)

    # Write especies.json
    especies_path = os.path.join(db_dir, 'especies.json')
    with open(especies_path, 'w', encoding='utf-8') as f:
        json.dump(species_list, f, ensure_ascii=False, indent=2)
    print(f"OK -> {especies_path}")
    print(f"  especies: {len(species_list)}")

    # Write plantas.json
    plantas_path = os.path.join(db_dir, 'plantas.json')
    with open(plantas_path, 'w', encoding='utf-8') as f:
        json.dump(plantas_list, f, ensure_ascii=False, indent=2)
    print(f"OK -> {plantas_path}")
    print(f"  plantas: {len(plantas_list)}")

    # Write paises.json
    paises_path = os.path.join(db_dir, 'paises.json')
    with open(paises_path, 'w', encoding='utf-8') as f:
        json.dump(paises_list, f, ensure_ascii=False, indent=2)
    print(f"OK -> {paises_path}")
    print(f"  paises: {len(paises_list)}")

    print("\nMuestras:")
    print("  especie:", species_list[:2])
    print("  planta: ", plantas_list[:2])
    print("  pais:   ", paises_list[:3])


if __name__ == '__main__':
    mdb = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), '..', '.data', 'sagmod.mdb')
    main(mdb)