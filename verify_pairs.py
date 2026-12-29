"""
Verificación por folio de pallet: empareja inspecciones (.INS) con despachos
(.DES) compartiendo folios de pallet y marca errores C (cajas), M (mercado) y
F (fechas). Sirve tanto al modal "Verificar" como al informe PDF exportable.

La unidad de reporte es CADA FOLIO INDIVIDUAL (1x1), no pares agrupados.
Los archivos sin contraparte se listan como "sin par".
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parsers.des_parser import parse_des_file
from parsers.ins_parser import parse_ins_file
from parsers.rep_parser import parse_rep_file
from parsers.int_parser import parse_int_file
from parsers.det_parser import parse_det_file, DETFile
from parsers.planta_helper import extract_planta_code, planta_dirname
from parsers.flat_io import detect_content_type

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


def _parse_fecha(fecha):
    """Convierte 'aaaaMMdd' a datetime.date o None si fecha inválida."""
    from datetime import datetime
    if not fecha or len(fecha) != 8 or not fecha.isdigit() or fecha == '00000000':
        return None
    try:
        return datetime.strptime(fecha, '%Y%m%d').date()
    except ValueError:
        return None


def _check_fecha_flag(fecha_ins, fecha_des, max_days=60):
    """
    Verifica si hay error por fechas.
    Solo flagea si la fecha de despacho es más de max_days posterior a la inspección.
    
    Devuelve: (flag_f, message) where flag_f is bool and message is error text or None
    """
    from datetime import date, datetime
    d_ins = _parse_fecha(fecha_ins)
    d_des = _parse_fecha(fecha_des)
    
    # Si no hay fechas válidas, no hay error
    if not d_ins or not d_des:
        return False, None
    
    # Si la fecha de despacho es anterior o igual a la inspección, está bien
    if d_des <= d_ins:
        return False, None
    
    # Calcular diferencia en días
    diff_days = (d_des - d_ins).days
    
    # Flag solo si supera max_days
    if diff_days > max_days:
        return True, f"Fechas: inspección {_fmt_fecha(fecha_ins)} vs despacho {_fmt_fecha(fecha_des)} ({diff_days} días de diferencia)"
    return False, None


def _get_current_date():
    """Obtiene la fecha actual del sistema"""
    from datetime import datetime
    return datetime.now().date()


def _check_ins_without_des(fecha_ins, max_days=60):
    """
    Verifica si una inspección sin despacho aún puede ser válida.
    
    Devuelve: True si la inspección es RECIENTE (< max_days) y puede mostrarse como OK,
              False si la inspección es ANTIGUA y debe mostrarse como error.
    """
    from datetime import date
    d_ins = _parse_fecha(fecha_ins)
    if not d_ins:
        return False
    today = _get_current_date()
    days_since_ins = (today - d_ins).days
    return days_since_ins <= max_days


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


def build_verify_pairs(des_folder, ins_folder):
    """Empareja .INS y .DES por folios de pallet compartidos.

    Devuelve un dict con:
      rows:   lista de filas (1x1 por folio), ordenada para el informe.
      totals: resumen agregado.
      errors: archivos que no se pudieron leer.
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
    paired_folios = set()  # rastrear folios que ya están emparejados

    # --- Pares con solapamiento (1 fila por folio) ----------------------------
    for ins_fn, ins in ins_docs.items():
        i_fol = ins_folios[ins_fn]
        for des_fn, des in des_docs.items():
            shared = [f for f in i_fol if f in des_folios[des_fn]]
            if not shared:
                continue
            for folio in shared:
                paired_folios.add(folio)
                cajas_ins = i_fol[folio]
                cajas_des = des_folios[des_fn][folio]

                mercado_ins = ins.mercado_pais_1
                mercado_des = des.mercado
                flag_c = cajas_ins != cajas_des
                flag_m = (mercado_ins != mercado_des)
                flag_f, fecha_error_msg = _check_fecha_flag(ins.fecha_tentativa, des.fecha_despacho)

                errors_txt = []
                if flag_f and fecha_error_msg:
                    errors_txt.append(fecha_error_msg)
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
                
                # Severity: C=4 (muy crítico), M=3 (crítico), F=2, S=1 (warning), OK=0
                severity = max([{'C': 4, 'M': 3, 'F': 2, 'S': 1}.get(f, 0) for f in flags]) if flags else 0

                rows.append({
                    'kind': 'pair',
                    'sif': ins.solicitud,
                    'des_corr': des.correlativo,
                    'folio': folio,
                    'cajas_folio': cajas_des,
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
                    'flag_c': flag_c,
                    'flag_m': flag_m,
                    'flag_f': flag_f,
                    'flags': flags,
                    'n_flags': len(flags),
                    'severity': severity,
                    'error_summary': errors_txt,
                    'des_name': des_fn,
                    'ins_name': ins_fn,
                })

    # --- INS sin ningún folio compartido -> "sin par" (1 fila por folio) -------------
    for ins_fn, ins in ins_docs.items():
        i_fol = ins_folios[ins_fn]
        unpaired_folios = [f for f in i_fol if f not in paired_folios]
        for folio in unpaired_folios:
            p = next((p for p in ins.pallets if p.folio_pallet == folio), None)
            if not p:
                continue
            rows.append({
                'kind': 'unpaired_ins',
                'sif': ins.solicitud,
                'des_corr': '—',
                'folio': folio,
                'cajas_folio': p.cajas,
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
                'flag_c': False,
                'flag_m': False,
                'flag_f': False,
                'flags': [],
                'n_flags': 0,
                'severity': 3,  # Sin par es crítico (igual que M)
                'error_summary': [f'Folio {folio} inspeccionado sin despacho'],
                'des_name': '—',
                'ins_name': ins_fn,
            })

    # --- DES sin ningún folio compartido -> "sin par" (1 fila por folio) ----------
    for des_fn, des in des_docs.items():
        d_fol = des_folios[des_fn]
        unpaired_folios = [f for f in d_fol if f not in paired_folios]
        for folio in unpaired_folios:
            p = next((p for p in des.pallets if p.folio_pallet == folio), None)
            if not p:
                continue
            rows.append({
                'kind': 'unpaired_des',
                'sif': des.correlativo,
                'sif_is_corr': True,
                'des_corr': des.correlativo,
                'folio': folio,
                'cajas_folio': p.cajas,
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
                'flag_c': False,
                'flag_m': False,
                'flag_f': False,
                'flags': [],
                'n_flags': 0,
                'severity': 3,  # Sin par es crítico (igual que M)
                'error_summary': [f'Folio {folio} despachado sin inspección (correlativo {des.correlativo})'],
                'des_name': des_fn,
                'ins_name': '—',
            })

    # Orden: errores críticos primero, luego por (sif, des_corr, folio), luego sin par (INS primero, DES después)
    def _sort_key(r):
        kind_order = {'pair': 0, 'unpaired_ins': 1, 'unpaired_des': 2}
        # Severity: C=4 (muy crítico), M=3 (crítico), F=2, S=1 (warning), OK=0
        # Invertir para orden descendente: errores críticos primero
        severity = r.get('severity', 0)
        return (-severity, kind_order.get(r['kind'], 9), r['sif'], r['des_corr'], r['folio'])

    rows.sort(key=_sort_key)

    # Recalcular totales: ahora contamos filas en lugar de pares
    n_pairs = sum(1 for r in rows if r['kind'] == 'pair')
    n_flagged = sum(1 for r in rows if r['n_flags'] > 0)
    n_unpaired = sum(1 for r in rows if r['kind'] != 'pair')
    
    return {
        'rows': rows,
        'totals': {
            'des': len(des_docs),
            'ins': len(ins_docs),
            'pairs': n_pairs,
            'unpaired': n_unpaired,
            'flagged': n_flagged,
        },
        'errors': des_err + ins_err,
    }


# ---------------------------------------------------------------------------
# Verificación agrupada por planta
# ---------------------------------------------------------------------------

def _pair_des_ins(ins_docs, des_docs, det_docs=None, planta_code='', include_ok_pairs=True):
    """Empareja docs .INS y .DES por folios. Devuelve lista de filas.

    Los folios que aparecen en un archivo DET se consideran cancelados
    y se excluyen del emparejamiento, pero se listan por separado en det_rows.
    
    Si include_ok_pairs=False, solo se devuelven filas con errores (n_flags > 0).
    """
    ins_folios = {fn: _folios(doc) for fn, doc in ins_docs.items()}
    des_folios = {fn: _folios(doc) for fn, doc in des_docs.items()}

    # Precompartir: por cada folio, qué .DES lo despachan (para el "sin par" de INS)
    des_by_folio = {}
    for fn, fol in des_folios.items():
        for f in fol:
            des_by_folio.setdefault(f, set()).add(fn)

    # Folios cancelados por DET - procesar primero para excluirlos de los unpaired_des
    cancelled_folios = set()
    det_rows = []
    if det_docs:
        # Identificar todos los folios DES que NO están en INS (unpaired_des potenciales)
        des_without_ins_folios = set()
        # Identificar todos los folios que sí están en INS (para el historial de "con inspección")
        des_with_ins_folios = set()
        
        for des_fn, des in des_docs.items():
            for folio in des_folios[des_fn]:
                # Verificar si este folio está en algún INS
                in_any_ins = False
                for ins_fn, ins in ins_docs.items():
                    if folio in ins_folios[ins_fn]:
                        in_any_ins = True
                        break
                if in_any_ins:
                    des_with_ins_folios.add(folio)
                else:
                    des_without_ins_folios.add(folio)
        
        for det_fn, det in det_docs.items():
            if isinstance(det, DETFile):
                for folio in det.folio_set:
                    cancelled_folios.add(folio)
                
                # Calcular folios eliminados por DET
                det_folios_set = det.folio_set
                # Folios que están en DET y también en DES sin INSP -> not_counted (eliminados sin inspección)
                folios_not_counted = [f for f in det_folios_set if f in des_without_ins_folios]
                # Folios que están en DET y sí estaban inspeccionados -> con_inspeccion
                folios_with_ins = [f for f in det_folios_set if f in des_with_ins_folios]
                
                det_rows.append({
                    'kind': 'det',
                    'correlativo': det.correlativo,
                    'planta_code': det.planta[-3:].zfill(3) if len(det.planta) >= 3 else det.planta,
                    'planta_display': det.planta,
                    'folio_count': len(det.folios),
                    'folios': [f.folio_pallet for f in det.folios],  # Array de strings - todos los folios
                    'folios_with_ins': folios_with_ins,  # Folios que tenían inspección previa
                    'not_counted': folios_not_counted,  # Folios eliminados sin tener inspección previa
                    'file_name': det_fn,
                })

    rows = []
    paired_folios = set()
    
    # Contadores para estadísticas por planta
    n_pairs_total = 0
    n_ok_pairs = 0

    # --- Pares con solapamiento -------------------------------------------
    for ins_fn, ins in ins_docs.items():
        i_fol = ins_folios[ins_fn]
        for des_fn, des in des_docs.items():
            shared = [f for f in i_fol if f in des_folios[des_fn]]
            if not shared:
                continue
            for folio in shared:
                # Saltar folios cancelados por DET
                if folio in cancelled_folios:
                    continue
                paired_folios.add(folio)
                cajas_ins = i_fol[folio]
                cajas_des = des_folios[des_fn][folio]
                mercado_ins = ins.mercado_pais_1
                mercado_des = des.mercado

                # M-flag: comparar solo mercados primarios
                flag_m = (mercado_ins != mercado_des)

                # S-flag: mercado secundario presente en la inspección
                flag_m_sec = ins.tiene_mercado_secundario if hasattr(ins, 'tiene_mercado_secundario') else False

                flag_c = cajas_ins != cajas_des
                flag_f, fecha_error_msg = _check_fecha_flag(ins.fecha_tentativa, des.fecha_despacho)

                errors_txt = []
                if flag_f and fecha_error_msg:
                    errors_txt.append(fecha_error_msg)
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
                if flag_m_sec:
                    flags.append('S')
                
                # n_flags_critical solo cuenta C, M, F (no S) - S es warning amarillo
                n_flags_critical = len([f for f in flags if f != 'S'])
                
                # Severity: C=4 (muy crítico), M=3 (crítico), F=2, S=1 (warning), OK=0
                severity = max([{'C': 4, 'M': 3, 'F': 2, 'S': 1}.get(f, 0) for f in flags]) if flags else 0
                
                n_pairs_total += 1
                if n_flags_critical == 0:
                    n_ok_pairs += 1

                # Solo agregar a rows si include_ok_pairs o tiene errores críticos (C, M, F)
                # El flag S (mercado secundario) es solo warning, se muestra con n_flags=0
                if include_ok_pairs or n_flags_critical > 0 or flag_m_sec:
                    rows.append({
                        'kind': 'pair',
                        'sif': ins.solicitud,
                        'des_corr': des.correlativo,
                        'folio': folio,
                        'cajas_folio': cajas_des,
                        'planta': des.planta,
                        'planta_display': _display(des.planta, get_planta_name),
                        'planta_code': planta_code,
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
                        'flag_c': flag_c,
                        'flag_m': flag_m,
                        'flag_f': flag_f,
                        'flag_m_sec': flag_m_sec,
                        'flags': flags,
                        'n_flags': n_flags_critical,  # Solo cuenta flags críticos
                        'severity': severity,
                        'error_summary': errors_txt,
                        'des_name': des_fn,
                        'ins_name': ins_fn,
                    })

    # --- INS sin par -------------------------------------------------------
    for ins_fn, ins in ins_docs.items():
        i_fol = ins_folios[ins_fn]
        for folio in [f for f in i_fol if f not in paired_folios]:
            if folio in cancelled_folios:
                continue
            p = next((p for p in ins.pallets if p.folio_pallet == folio), None)
            if not p:
                continue
            
            # Verificar si la inspección es reciente (< 60 días) - si es reciente, no es error
            is_recent = _check_ins_without_des(ins.fecha_tentativa)
            
            # Si es reciente y no tiene mercado secundario, no es error
            if is_recent:
                continue
            
            flag_m_sec = ins.tiene_mercado_secundario if hasattr(ins, 'tiene_mercado_secundario') else False
            
            rows.append({
                'kind': 'unpaired_ins',
                'sif': ins.solicitud,
                'des_corr': '—',
                'folio': folio,
                'cajas_folio': p.cajas,
                'planta': ins.planta,
                'planta_display': _display(ins.planta, get_planta_name),
                'planta_code': planta_code,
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
                'flag_c': False,
                'flag_m': False,
                'flag_f': False,
                'flag_m_sec': flag_m_sec,
                'flags': ['S'] if flag_m_sec else [],
                'n_flags': 0,  # Flag S es warning, no error crítico
                'severity': 3 if not is_recent else 0,  # Sin par es crítico si no es reciente
                'error_summary': [f'Folio {folio} inspeccionado sin despacho - {ins.solicitud}'],
                'des_name': '—',
                'ins_name': ins_fn,
            })

    # --- DES sin par -------------------------------------------------------
    for des_fn, des in des_docs.items():
        d_fol = des_folios[des_fn]
        for folio in [f for f in d_fol if f not in paired_folios]:
            if folio in cancelled_folios:
                continue
            p = next((p for p in des.pallets if p.folio_pallet == folio), None)
            if not p:
                continue
            rows.append({
                'kind': 'unpaired_des',
                'sif': des.correlativo,
                'sif_is_corr': True,
                'des_corr': des.correlativo,
                'folio': folio,
                'cajas_folio': p.cajas,
                'planta': des.planta,
                'planta_display': _display(des.planta, get_planta_name),
                'planta_code': planta_code,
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
                'flag_c': False,
                'flag_m': False,
                'flag_f': False,
                'flag_m_sec': False,
                'flags': [],
                'n_flags': 0,
                'severity': 3,  # Sin par es crítico (igual que M)
                'error_summary': [f'Folio {folio} despachado sin inspección (correlativo {des.correlativo})'],
                'des_name': des_fn,
                'ins_name': '—',
            })

    # Orden: errores críticos primero, luego por (sif, des_corr, folio), luego sin par (INS primero, DES después)
    def _sort_key(r):
        kind_order = {'pair': 0, 'unpaired_ins': 1, 'unpaired_des': 2}
        # Severity: C=4 (muy crítico), M=3 (crítico), F=2, S=1 (warning), OK=0
        # Invertir para orden descendente: errores críticos primero
        severity = r.get('severity', 0)
        return (-severity, kind_order.get(r['kind'], 9), r['sif'], r['des_corr'], r['folio'])

    rows.sort(key=_sort_key)
    
    return {
        'rows': rows,
        'det_rows': det_rows,
        'n_pairs': n_pairs_total,
        'n_ok_pairs': n_ok_pairs,
    }


def _calc_rep_summary(rep_rows):
    """Calcula resumen de cajas por operación y marca.
    
    Devuelve un dict con:
      - added: cajas agregadas (marca 'A', verde)
      - modified: cajas modificadas (marca 'M', amarillo)
      - deleted: cajas borradas/eliminadas (marca 'E', rojo)
    """
    summary = {
        'added': {'cajas': 0, 'operaciones': []},
        'modified': {'cajas': 0, 'operaciones': []},
        'deleted': {'cajas': 0, 'operaciones': []},
    }
    
    for entry in rep_rows:
        marca = entry.get('marca', '')
        cajas = entry.get('cajas', 0)
        solicitud = entry.get('solicitud', '')
        
        if marca == 'A':  # Agregado - verde
            summary['added']['cajas'] += cajas
            summary['added']['operaciones'].append(solicitud)
        elif marca == 'M':  # Modificado - amarillo
            summary['modified']['cajas'] += cajas
            summary['modified']['operaciones'].append(solicitud)
        elif marca == 'E':  # Eliminado/Borrado - rojo
            summary['deleted']['cajas'] += cajas
            summary['deleted']['operaciones'].append(solicitud)
    
    return summary


_DEFAULT_PARSE_CACHE = None


def _get_default_parse_cache(data_dir):
    """Caché de parseo compartida del proceso (se crea una sola vez;
    si se usa más de un data_dir, la primera manda)."""
    global _DEFAULT_PARSE_CACHE
    if _DEFAULT_PARSE_CACHE is None:
        from parsers.parse_cache import ParseCache
        _DEFAULT_PARSE_CACHE = ParseCache(data_dir=data_dir)
    return _DEFAULT_PARSE_CACHE


def build_verify_pairs_by_plant(data_dir, cache=None):
    """Verificación por folio agrupada por planta.

    Escanea la estructura data/planta_{code}/{ext}/ y la estructura plana
    legacy data/{ext}/. Empareja .INS y .DES por folios, e incluye .REP y
    .INT en el informe.

    `cache` (parsers.parse_cache.ParseCache) hace el parseo incremental:
    solo se re-lee el disco los archivos cuyo mtime+size cambió. Por
    defecto usa la caché compartida del proceso (persistida en
    .data/.meta/verify_file_cache.json + verify_result_cache.json,
    esta última con la comparación completa validada por huella).

    Devuelve:
      plants: {code: {code, rows, rep_rows, int_rows, file_count}}
      totals: resumen agregado global
      errors: archivos que no se pudieron leer
    """
    if cache is None:
        cache = _get_default_parse_cache(data_dir)
    all_errors = []
    # {plant_code: {'des': {fn: path}, 'ins': {...}, ...}}
    plant_files = {}

    def _add(plant_code, ext, fn, path):
        plant_files.setdefault(plant_code, {'des': {}, 'ins': {}, 'rep': {}, 'int': {}, 'det': {}, 'txt': {}})
        plant_files[plant_code][ext][fn] = path

    # 1. Estructura por planta (nueva): data/planta_{code}/{ext}/
    for entry in sorted(os.listdir(data_dir)):
        if not entry.startswith('planta_'):
            continue
        plant_dir = os.path.join(data_dir, entry)
        if not os.path.isdir(plant_dir):
            continue
        # Normalizar el código de planta a 3 dígitos (las carpetas pueden
        # venir como planta_90702017 desde versiones anteriores).
        pc = extract_planta_code(entry.replace('planta_', ''))
        for ext in ['des', 'ins', 'rep', 'int', 'det', 'txt']:
            ext_dir = os.path.join(plant_dir, ext)
            if not os.path.isdir(ext_dir):
                continue
            for fn in sorted(os.listdir(ext_dir)):
                if fn.upper().endswith(f'.{ext.upper()}'):
                    _add(pc, ext, fn, os.path.join(ext_dir, fn))
                elif ext == 'txt':
                    # .txt files can contain any type - check for .det/.txt detection later
                    _add(pc, 'txt', fn, os.path.join(ext_dir, fn))

    # 2. Estructura plana legacy: data/{ext}/
    for ext in ['des', 'ins', 'rep', 'int', 'det', 'txt']:
        ext_dir = os.path.join(data_dir, ext)
        if not os.path.isdir(ext_dir):
            continue
        for fn in sorted(os.listdir(ext_dir)):
            if fn.upper().endswith(f'.{ext.upper()}'):
                pc = extract_planta_code(fn)
                _add(pc, ext, fn, os.path.join(ext_dir, fn))
            elif ext == 'txt':
                # .txt files - detect content type on demand
                pc = extract_planta_code(fn)
                _add(pc, 'txt', fn, os.path.join(ext_dir, fn))

    # Caché de resultado: si ningún archivo cambió desde la última
    # comparación (huella de path+mtime+size), se devuelve sin parsear nada
    _scan_paths = [p for ext_files in plant_files.values() for d in ext_files.values() for p in d.values()]
    _fp = cache.fingerprint(_scan_paths)
    _cached_result = cache.get_result(_fp)
    if _cached_result is not None:
        return _cached_result

    # Procesar cada planta
    plants = {}
    for pc, ext_files in sorted(plant_files.items()):
        # Cargar archivos (con caché incremental: solo se re-parsean los que cambiaron)
        des_docs, ins_docs, rep_docs, int_docs, det_docs = {}, {}, {}, {}, {}
        for fn, path in ext_files['des'].items():
            doc, err = cache.get_doc('des', path, parse_des_file)
            if doc is not None:
                des_docs[fn] = doc
            else:
                all_errors.append({'name': fn, 'kind': 'des', 'error': err})
        for fn, path in ext_files['ins'].items():
            doc, err = cache.get_doc('ins', path, parse_ins_file)
            if doc is not None:
                ins_docs[fn] = doc
            else:
                all_errors.append({'name': fn, 'kind': 'ins', 'error': err})
        for fn, path in ext_files['rep'].items():
            doc, err = cache.get_doc('rep', path, parse_rep_file)
            if doc is not None:
                rep_docs[fn] = doc
            else:
                all_errors.append({'name': fn, 'kind': 'rep', 'error': err})
        for fn, path in ext_files['int'].items():
            doc, err = cache.get_doc('int', path, parse_int_file)
            if doc is not None:
                int_docs[fn] = doc
            else:
                all_errors.append({'name': fn, 'kind': 'int', 'error': err})
        for fn, path in ext_files['det'].items():
            doc, err = cache.get_doc('det', path, parse_det_file)
            if doc is not None:
                det_docs[fn] = doc
            else:
                all_errors.append({'name': fn, 'kind': 'det', 'error': err})
        # También cargar .txt como DET si el contenido lo indica
        for fn, path in ext_files['txt'].items():
            if fn not in det_docs:  # No ya procesado como .det
                doc, _err = cache.get_doc('det', path, parse_det_file)
                if doc is not None:
                    det_docs[fn] = doc
                # Si falla, no es un DET válido, lo ignoramos (no se cachea el fallo)

        # Pares DES-INS (excluyendo folios cancelados por DET)
        pair_result = _pair_des_ins(ins_docs, des_docs, det_docs, pc, include_ok_pairs=True)
        rows = pair_result['rows']
        det_rows = pair_result['det_rows']
        n_pairs = pair_result['n_pairs']
        n_ok_pairs = pair_result['n_ok_pairs']

        # REP rows - using rep.operaciones instead of rep.entries
        rep_rows = []
        for fn, rep in rep_docs.items():
            for entry in rep.operaciones:
                rep_rows.append({
                    'kind': 'rep',
                    'file_name': fn,
                    'marca': entry.marca,
                    'solicitud': entry.solicitud,
                    'folio_pallet': entry.folio_pallet,
                    'cajas': entry.cajas,
                    'especie': getattr(entry, 'especie', ''),
                    'planta_code': pc,
                })

        # INT rows
        int_rows = []
        for fn, int_doc in int_docs.items():
            for p in int_doc.pallets:
                int_rows.append({
                    'kind': 'int',
                    'file_name': fn,
                    'folio_pallet': p.folio_pallet,
                    'cajas': p.cajas,
                    'especie': getattr(p, 'especie', ''),
                    'pais': getattr(p, 'pais', ''),
                    'planta_code': pc,
                })
        
        # Calcular resumen de repaletizaciones
        rep_summary = _calc_rep_summary(rep_rows)
        
        # Determinar si la planta tiene errores o está OK
        # Una planta está OK si:
        # 1. No tiene filas con errores críticos (C, M, F) - flag S es solo warning
        # 2. No hay DES/INS sin par (unpaired)
        # Nota: flag S (mercado secundario) es amarillo, no rojo - no afecta ok_status
        has_critical_errors = any(
            r['kind'] in ('pair', 'unpaired_ins', 'unpaired_des') and r.get('n_flags', 0) > 0
            for r in rows
        )
        has_unpaired = any(r['kind'] in ('unpaired_ins', 'unpaired_des') for r in rows)
        # OK si no hay errores críticos ni unpaired (warnings S son solo amarillos)
        ok_status = not has_critical_errors and not has_unpaired

        plants[pc] = {
            'code': pc,
            'rows': rows,
            'rep_rows': rep_rows,
            'int_rows': int_rows,
            'det_rows': det_rows,
            'file_count': {
                'des': len(des_docs),
                'ins': len(ins_docs),
                'rep': len(rep_docs),
                'int': len(int_docs),
                'det': len(det_docs),
            },
            'ok_status': ok_status,
            'rep_summary': rep_summary,
            'n_ok_pairs': n_ok_pairs,
        }

    # Caché: limpia entradas de archivos que ya no existen y persiste
    # (commit es no-op si nada cambió; solo toca disco cuando se reparsó algo)
    _all_paths = [p for ext_files in plant_files.values() for d in ext_files.values() for p in d.values()]
    cache.prune(_all_paths)
    cache.commit()

    # Totales globales
    all_rows = [r for p in plants.values() for r in p['rows']]
    all_det_rows = [r for p in plants.values() for r in p.get('det_rows', [])]
    n_pairs = sum(1 for r in all_rows if r['kind'] == 'pair')
    n_flagged = sum(1 for r in all_rows if r['n_flags'] > 0)
    n_unpaired = sum(1 for r in all_rows if r['kind'] != 'pair')
    n_det = len(all_det_rows)

    result = {
        'plants': plants,
        'totals': {
            'des': sum(p['file_count']['des'] for p in plants.values()),
            'ins': sum(p['file_count']['ins'] for p in plants.values()),
            'rep': sum(p['file_count']['rep'] for p in plants.values()),
            'int': sum(p['file_count']['int'] for p in plants.values()),
            # det/det_files = nº de ARCHIVOS DET (como des/ins/rep/int).
            # det_folios = nº de FOLIOS anulados (antes se duplicaba bajo 'det').
            'det_files': sum(p['file_count']['det'] for p in plants.values()),
            'det': sum(p['file_count']['det'] for p in plants.values()),
            'det_folios': n_det,
            'pairs': n_pairs,
            'unpaired': n_unpaired,
            'flagged': n_flagged,
            'rep_entries': sum(len(p['rep_rows']) for p in plants.values()),
            'int_entries': sum(len(p['int_rows']) for p in plants.values()),
            'n_plants': len(plants),
        },
        'errors': all_errors,
    }

    # Persistir la comparación bajo la huella del estado actual: la próxima
    # vez que los archivos sigan idénticos, build_verify_pairs_by_plant
    # la devuelve sin tocar el parseo ni el emparejado.
    cache.save_result(_fp, result)
    return result
