"""Genera db/reference_data.json desde data/sagmod.mdb usando access_parser.

Uso: python scripts/generate_reference_data.py
Salida: db/reference_data.json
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

    ref = {
        'especies': [],
        'paises': [],
        'plantas': [],
        'mercados': [],
    }

    # --- ESPECIES (GESPECIE: ES_COD_ESP / ES_NOM_ESP / ES_VIG_INS) ---
    if 'GESPECIE' in names:
        parsed = db.get_table('GESPECIE').parse()
        for row in rows_by_key(parsed, 'ES_COD_ESP'):
            codigo = s(row.get('ES_COD_ESP'))
            nombre = str(row.get('ES_NOM_ESP', '')).strip()
            if codigo:
                ref['especies'].append({'codigo': codigo, 'nombre': nombre})

    # --- PLANTAS (GPLANTAS: PL_NUM_PLA / PL_NOMBRE) ---
    if 'GPLANTAS' in names:
        parsed = db.get_table('GPLANTAS').parse()
        for row in rows_by_key(parsed, 'PL_NUM_PLA'):
            codigo = s(row.get('PL_NUM_PLA'))
            nombre = str(row.get('PL_NOMBRE', '')).strip()
            if codigo:
                ref['plantas'].append({'codigo': codigo, 'nombre': nombre})

    # --- MERCADOS Y PAISES (GDESTINO) ---
    #   DE_MEGAMER  grupo megamercado
    #   DE_MERCADO  codigo mercado (puede coincidir con el codigo pais del .DES/.REP)
    #   DE_DESTINO  codigo destino
    #   DE_NOM_MEG  nombre megamercado
    #   DE_NOM_MER  nombre mercado
    #   DE_NOM_PAI  nombre pais
    if 'GDESTINO' in names:
        parsed = db.get_table('GDESTINO').parse()
        seen_mercados = set()
        seen_paises = set()
        for row in rows_by_key(parsed, 'DE_MERCADO'):
            mercado = s(row.get('DE_MERCADO'))
            destino = s(row.get('DE_DESTINO'))
            nom_mer = str(row.get('DE_NOM_MER', '')).strip()
            nom_meg = str(row.get('DE_NOM_MEG', '')).strip()
            nom_pai = str(row.get('DE_NOM_PAI', '')).strip()

            if mercado and mercado not in seen_mercados:
                seen_mercados.add(mercado)
                ref['mercados'].append({
                    'codigo': mercado,
                    'nombre': nom_mer or nom_meg or mercado,
                })
            if destino and destino not in seen_mercados:
                ref['mercados'].append({
                    'codigo': destino,
                    'nombre': nom_mer or destino,
                })
                seen_mercados.add(destino)

            # paises: el codigo pais del .DES (4 digitos) apunta al destino/mercado
            nombre_pais = nom_pai or nom_mer
            for cand in {mercado, destino}:
                if cand and nombre_pais and cand not in seen_paises:
                    seen_paises.add(cand)
                    ref['paises'].append({'codigo': cand, 'nombre': nombre_pais})
                # alias de 4 digitos con padding (formato plano usa nnnn)
                padded = cand.zfill(4) if cand.isdigit() else None
                if padded and padded != cand and padded not in seen_paises and nombre_pais:
                    seen_paises.add(padded)
                    ref['paises'].append({'codigo': padded, 'nombre': nombre_pais})

    ref['especies'].sort(key=lambda x: x['codigo'])
    ref['plantas'].sort(key=lambda x: int(x['codigo']) if x['codigo'].isdigit() else 0)
    ref['mercados'].sort(key=lambda x: x['codigo'])
    ref['paises'].sort(key=lambda x: x['codigo'])

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'db', 'reference_data.json')
    out = os.path.normpath(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(ref, f, ensure_ascii=False, indent=2)

    print(f"OK -> {out}")
    print(f"  especies: {len(ref['especies'])}")
    print(f"  plantas:  {len(ref['plantas'])}")
    print(f"  mercados: {len(ref['mercados'])}")
    print(f"  paises:   {len(ref['paises'])}")
    print("Muestras:")
    print("  especie:", ref['especies'][:2])
    print("  planta: ", ref['plantas'][:2])
    print("  mercado:", ref['mercados'][:3])
    print("  pais:   ", ref['paises'][:3])


if __name__ == '__main__':
    mdb = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'sagmod.mdb')
    main(mdb)
