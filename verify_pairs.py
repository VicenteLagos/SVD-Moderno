"""
Verificación por folio de pallet: empareja inspecciones (.INS) con despachos
(.DES) compartiendo folios de pallet y marca errores C (cajas), M (mercado) y
F (fechas). Sirve tanto al modal "Verificar" como al informe PDF exportable.

Un .INS puede repartirse en varios .DES (muchos-a-muchos), por lo que la
unidad de reporte es el PAR (sif, folio de despacho) que comparte al menos un
folio de pallet. Los archivos sin contraparte se listan como "sin par".
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parsers.des_parser import parse_des_file
from parsers.ins_parser import parse_ins_file

try:
    from parsers.mdb_parser import (
        get_especie_name,
        get_mercado_name,
        get_pais_name,
        get_planta_name,
    )
except Exception:  # sin base de referencia -> mostrar solo el código
    get_especie_name = lambda c: c
    get_mercado_name = lambda c: c
    get_pais_name = lambda c: c
    get_planta_name = lambda c: c


def _fmt_fecha(fecha):
    """'aaaaMMdd' -> 'dd/mm/aaaa'. '00000000'/vacío -> '—' (sin fecha)."""
    if not fecha or len(fecha) != 8 or not fecha.isdigit() or fecha == '00000000':
        return '—'
    return f'{fecha[6:8]}/{fecha[4:6]}/{fecha[0:4]}'


def _display(code, resolver, default='—'):
    if not code:
        return default
    name = resolver(code)
    return f"{name} ({code})" if name != code else code


def _load_folder(folder, ext, parser):
    """Carga todos los archivos de un folder. Devuelve (docs, errors)."""
    docs, errors = {}, []
    if not os.path.isdir(folder):
        return docs, errors
    for fn in sorted(os.listdir(folder)):
        if not fn.upper().endswith(ext):
            continue
        path = os.path.join(folder, fn)
        try:
            docs[fn] = parser(path)
        except Exception as e:  # un archivo corrupto no debe romper el lote
            errors.append({'name': fn, 'kind': ext[1:].lower(), 'error': str(e)})
    return docs, errors


def _folios(doc):
    """{folio_pallet: cajas} de un .INS o .DES."""
    return {p.folio_pallet: p.cajas for p in doc.pallets if p.folio_pallet}


def build_verify_pairs(des_folder, ins_folder, pending_file_path=None):
    """Empareja .INS y .DES por folios de pallet compartidos. 
    
    Devuelve un dict con:
      rows:   lista de filas (pares + sin par), ordenada para el informe.
      totals: resumen agregado.
      errors: archivos que no se pudieron leer.
      
    Args:
        des_folder: carpeta con archivos .DES
        ins_folder: carpeta con archivos .INS  
        pending_file_path: ruta opcional al archivo verificacion_pending.json
    """
    des_docs, des_err = _load_folder(des_folder, '.DES', parse_des_file)
    ins_docs, ins_err = _load_folder(ins_folder, '.INS', parse_ins_file)

    ins_folios = {fn: _folios(doc) for fn, doc in ins_docs.items()}
    des_folios = {fn: _folios(doc) for fn, doc in des_docs.items()}

    # Precompartir: por cada folio, qué .DES lo despachan (para el "sin par" de INS)
    des_by_folio = {}
    for fn, fol in des_folios.items():
        for f in fol:
            des_by_folio.setdefault(f, set()).add(fn)

    rows = []

    # --- Pares con solapamiento --------------------------------------------
    for ins_fn, ins in ins_docs.items():
        i_fol = ins_folios[ins_fn]
        paired_des = set()
        for des_fn, des in des_docs.items():
            shared = [f for f in i_fol if f in des_folios[des_fn]]
            if not shared:
                continue
            paired_des.add(des_fn)
            cajas_ins = sum(i_fol[f] for f in shared)
            cajas_des = sum(des_folios[des_fn][f] for f in shared)

            mercado_ins = ins.mercado_pais_1
            mercado_des = des.mercado
            flag_c = cajas_ins != cajas_des
            flag_m = (mercado_ins != mercado_des)
            flag_f = (ins.fecha_tentativa != des.fecha_despacho)

            errors_txt = []
            if flag_f:
                errors_txt.append(
                    f"Fechas no coinciden: inspección {_fmt_fecha(ins.fecha_tentativa)} "
                    f"vs despacho {_fmt_fecha(des.fecha_despacho)}"
                )
            if flag_c:
                errors_txt.append(
                    f"Cajas no coinciden: {cajas_ins} inspeccionadas vs {cajas_des} despachadas"
                )
            if flag_m:
                errors_txt.append(
                    f"Mercado no coincide: inspección {_display(mercado_ins, get_mercado_name, '—')} "
                    f"vs despacho {_display(mercado_des, get_mercado_name, '—')}"
                )

            flags = []
            if flag_c:
                flags.append('C')
            if flag_m:
                flags.append('M')
            if flag_f:
                flags.append('F')

            rows.append({
                'kind': 'pair',
                'sif': ins.solicitud,
                'des_corr': des.correlativo,
                'n_folios': len(shared),
                'folios': shared,
                'planta': des.planta,
                'planta_display': _display(des.planta, get_planta_name),
                'fecha_ins': ins.fecha_tentativa,
                'fecha_ins_display': _fmt_fecha(ins.fecha_tentativa),
                'fecha_des': des.fecha_despacho,
                'fecha_des_display': _fmt_fecha(des.fecha_despacho),
                'especie': ins.especie,
                'especie_display': _display(ins.especie, get_especie_name, '—'),
                'mercado': mercado_des,
                'mercado_display': _display(mercado_des, get_mercado_name, '—'),
                'ins_mercado': mercado_ins,
                'ins_mercado_display': _display(mercado_ins, get_mercado_name, '—'),
                'cajas_desp': cajas_des,
                'cajas_ins': cajas_ins,
                'flag_c': flag_c,
                'flag_m': flag_m,
                'flag_f': flag_f,
                'flags': flags,
                'n_flags': len(flags),
                'error_summary': errors_txt,
                'des_name': des_fn,
                'ins_name': ins_fn,
            })

        # INS sin ningún .DES compartido -> "sin par"
        if not paired_des:
            rows.append({
                'kind': 'unpaired_ins',
                'sif': ins.solicitud,
                'des_corr': '—',
                'n_folios': len(ins.pallets),
                'folios': [],
                'planta': ins.planta,
                'planta_display': _display(ins.planta, get_planta_name),
                'fecha_ins': ins.fecha_tentativa,
                'fecha_ins_display': _fmt_fecha(ins.fecha_tentativa),
                'fecha_des': '',
                'fecha_des_display': '—',
                'especie': ins.especie,
                'especie_display': _display(ins.especie, get_especie_name, '—'),
                'mercado': '',
                'mercado_display': '—',
                'ins_mercado': ins.mercado_pais_1,
                'ins_mercado_display': _display(ins.mercado_pais_1, get_mercado_name, '—'),
                'cajas_desp': 0,
                'cajas_ins': sum(p.cajas for p in ins.pallets),
                'flag_c': False,
                'flag_m': False,
                'flag_f': False,
                'flags': [],
                'n_flags': 0,
                'error_summary': [f'{len(ins.pallets)} folios inspeccionados sin despacho'],
                'des_name': '—',
                'ins_name': ins_fn,
            })

    # --- .DES sin ningún .INS compartido -> "sin par" -----------------------
    for des_fn, des in des_docs.items():
        has_pair = any(r.get('des_name') == des_fn for r in rows if r['kind'] == 'pair')
        if has_pair:
            continue
        rows.append({
            'kind': 'unpaired_des',
            'sif': '—',
            'des_corr': des.correlativo,
            'n_folios': len(des.pallets),
            'folios': [],
            'planta': des.planta,
            'planta_display': _display(des.planta, get_planta_name),
            'fecha_ins': '',
            'fecha_ins_display': '—',
            'fecha_des': des.fecha_despacho,
            'fecha_des_display': _fmt_fecha(des.fecha_despacho),
            'especie': '',
            'especie_display': '—',
            'mercado': des.mercado,
            'mercado_display': _display(des.mercado, get_mercado_name, '—'),
            'ins_mercado': '',
            'ins_mercado_display': '—',
            'cajas_desp': sum(p.cajas for p in des.pallets),
            'cajas_ins': 0,
            'flag_c': False,
            'flag_m': False,
            'flag_f': False,
            'flags': [],
            'n_flags': 0,
            'error_summary': [f'{len(des.pallets)} folios despachados sin inspección'],
            'des_name': des_fn,
            'ins_name': '—',
        })

    # Orden: pares por (sif, des_corr), luego sin par (INS primero, DES después)
    def _sort_key(r):
        kind_order = {'pair': 0, 'unpaired_ins': 1, 'unpaired_des': 2}
        return (kind_order.get(r['kind'], 9), r['sif'], r['des_corr'])

    rows.sort(key=_sort_key)

    # Cargar pendientes y marcar filas
    pending_keys = set()
    
    if pending_file_path:
        from pathlib import Path
        pending_file = Path(pending_file_path)
        if pending_file.exists():
            try:
                with open(pending_file, 'r') as f:
                    pending_data = json.load(f)
                    pending_keys = set(pending_data.keys())
            except:
                pass
    
    for r in rows:
        key = f"{r['sif']}|{r['des_corr']}|{r['kind']}"
        r['pending'] = key in pending_keys

    flagged = sum(1 for r in rows if r['n_flags'] > 0)
    unpaired = sum(1 for r in rows if r['kind'] != 'pair')
    return {
        'rows': rows,
        'totals': {
            'des': len(des_docs),
            'ins': len(ins_docs),
            'pairs': sum(1 for r in rows if r['kind'] == 'pair'),
            'unpaired': unpaired,
            'flagged': flagged,
        },
        'errors': des_err + ins_err,
    }
