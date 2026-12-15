"""Limpieza semanal: consume los folios despachados (.DES) de INS/REP/DET.

Regla central: SOLO se borran folios que COINCIDEN.

  - folio .DES que aparece en INS, REP o DET de la misma planta
        -> "cadena verificada": el folio se quita de DES, INS, REP y DET.
  - folio .DES que NO aparece en ninguno de los tres
        -> "sospechoso" (error grave: despacho sin inspección):
           se queda en su .DES y se reporta.
  - folio .INS sin despacho -> "pendiente": se queda y queda registrado
    en el ledger ("las inspecciones que se quedan").

Seguridad:
  - Antes de modificar/borrar cada archivo se copia su original a
    .data/.meta/backup/<run>/.
  - El backup se BORRA si el archivo quedó totalmente consumido (todas sus
    líneas coincidieron) y se CONSERVA si quedó con folios no verificados.
  - El ledger (ligero, JSON) guarda por ejecución: consumidos, sospechosos
    y pendientes, para que la verificación distinga "despacho previo"
    (consumido en una limpieza) de un huérfano real.

Tipos que NO toca el Limpiar: .INT (interplanta) y los .txt no clasificados.
"""
import json
import shutil
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / 'data'
META_DIR = BASE_DIR / '.data' / '.meta'
BACKUP_DIR = META_DIR / 'backup'
LEDGER_FILE = META_DIR / 'ledger.json'

from parsers.planta_helper import extract_planta_code, planta_dirname

KINDS = ('des', 'ins', 'rep', 'det')


# ---------------------------------------------------------------------------
# Lectura de folios
# ---------------------------------------------------------------------------

def _read_lines(path):
    """Devuelve (líneas sin vacíos, line_ending original)."""
    raw = path.read_bytes()
    nl = '\r\n' if b'\r\n' in raw else '\n'
    text = raw.decode('utf-8-sig', errors='replace')
    lines = [l.rstrip('\r').strip() for l in text.split('\n')]
    return [l for l in lines if l], nl


def _line_key(kind, line):
    """Clave de folio (10 dígitos) de una línea de datos."""
    if kind == 'rep':
        # M/A/E + SSSSS + folio(10) + ...
        return line[6:16] if len(line) >= 16 else ''
    # des / ins / det: los primeros 10 caracteres de la línea
    return line[:10] if len(line) >= 10 else ''


def _patch_header_total(kind, header, n):
    """Corrige el campo 'total' del header al re-serializar."""
    if not header:
        return header
    if kind == 'rep':
        if len(header) >= 8 and header[4:8].isdigit():
            return header[:4] + str(n).zfill(4) + header[8:]
        return header
    # des / ins / det: total = últimos 4 dígitos del header
    if len(header) >= 4 and header[-4:].isdigit():
        return header[:-4] + str(n).zfill(4)
    return header


def _iter_plant_files(plant_code, kind):
    """Archivos de un tipo en la estructura por planta + legacy plano."""
    files = []
    pdir = DATA_DIR / planta_dirname(plant_code) / kind
    if pdir.is_dir():
        files += [f for f in sorted(pdir.glob('*')) if f.is_file() and f.suffix.lower() == f'.{kind}']
    legacy = DATA_DIR / kind
    if legacy.is_dir():
        files += [f for f in sorted(legacy.glob('*'))
                  if f.is_file() and f.suffix.lower() == f'.{kind}'
                  and extract_planta_code(f.name) == plant_code]
    return files


def _plant_folio_data(plant_code):
    """{tipo: {ruta: {'header','rows','keys','nl'}}} + sets de folios por tipo."""
    data = {}
    sets = {}
    for kind in KINDS:
        per_file = {}
        for f in _iter_plant_files(plant_code, kind):
            lines, nl = _read_lines(f)
            if not lines:
                continue
            header, rows = lines[0], lines[1:]
            rows = [r for r in rows if r != '&&']
            keys = [_line_key(kind, r) for r in rows]
            per_file[f] = {'header': header, 'rows': rows, 'keys': keys, 'nl': nl}
        data[kind] = per_file
        s = set()
        for info in per_file.values():
            s |= {k for k in info['keys'] if k}
        sets[kind] = s
    return data, sets


def _planta_codes():
    codes = set()
    for d in DATA_DIR.glob('planta_*'):
        if d.is_dir():
            codes.add(d.name.replace('planta_', ''))
    return sorted(codes)


# ---------------------------------------------------------------------------
# Cálculo
# ---------------------------------------------------------------------------

def _remove_map_for(kind, D, chain):
    """Qué folios se quitan de cada tipo."""
    if kind == 'des':
        return chain      # del .DES se van solo las cadenas verificadas
    return D              # ins / rep / det: se van los despachados


def _compute(plant_codes=None):
    """Cálculo puro de la cascada (sin tocar disco). {planta: {...}}."""
    plantas = plant_codes or _planta_codes()
    result = {}
    for pc in plantas:
        data, sets = _plant_folio_data(pc)
        D, I, R, T = sets['des'], sets['ins'], sets['rep'], sets['det']
        chain = D & (I | R | T)
        sospechosos = D - (I | R | T)
        pendientes = I - D

        files = []
        for kind in KINDS:
            remove = _remove_map_for(kind, D, chain)
            for f, info in data[kind].items():
                removed_keys = [k for k in info['keys'] if k and k in remove]
                keep = [k for k in info['keys'] if k and k not in remove]
                if not removed_keys:
                    continue
                files.append({
                    'kind': kind,
                    'file': f.name,
                    'path': str(f),
                    'header': info['header'],
                    'nl': info['nl'],
                    'rows': info['rows'],
                    'keys': info['keys'],
                    'keep_keys': keep,
                    'remove_keys': removed_keys,
                    'removed': len(removed_keys),
                    'kept': len(keep),
                    'will_delete': not keep,
                    'fully_consumed': not keep,
                })
        result[pc] = {
            'data': data,
            'chain': chain,
            'sospechosos': sorted(sospechosos),
            'pendientes': sorted(pendientes),
            'files': files,
            'counts': {
                'despachados': len(D),
                'inspecciones': len(I),
                'cadenas': len(chain),
                'sospechosos': len(sospechosos),
                'pendientes_ins': len(pendientes),
                'archivos_afectados': sum(1 for x in files if x['removed']),
                'archivos_borrados': sum(1 for x in files if x['will_delete']),
            },
        }
    return result


def plan_cleanup(plant_codes=None):
    """Dry-run: qué se quitaría/borraría sin tocar disco."""
    plan = _compute(plant_codes)
    out = {}
    for pc, r in plan.items():
        out[pc] = {
            'counts': r['counts'],
            'sospechosos': r['sospechosos'],
            'pendientes_ins': r['pendientes'],
            'files': [{k: x[k] for k in ('kind', 'file', 'removed', 'kept', 'will_delete', 'fully_consumed')}
                      for x in r['files']],
        }
    return {'plants': out, 'total': {
        'cadenas': sum(r['counts']['cadenas'] for r in plan.values()),
        'sospechosos': sum(r['counts']['sospechosos'] for r in plan.values()),
        'archivos_borrados': sum(r['counts']['archivos_borrados'] for r in plan.values()),
        'pendientes_ins': sum(r['counts']['pendientes_ins'] for r in plan.values()),
    }}


# ---------------------------------------------------------------------------
# Ledger (memoria liviana)
# ---------------------------------------------------------------------------

_RUNS_KEPT = 26          # ejecuciones conservadas en 'runs'
_CONSUMIDOS_CAP = 50000  # por planta; se evictan los más antiguos


def _load_ledger():
    if LEDGER_FILE.exists():
        try:
            return json.loads(LEDGER_FILE.read_text(encoding='utf-8'))
        except Exception:
            pass
    return {'consumidos': {}, 'pendientes_ins': {}, 'runs': []}


def _save_ledger(ledger):
    LEDGER_FILE.parent.mkdir(parents=True, exist_ok=True)
    LEDGER_FILE.write_text(json.dumps(ledger, indent=2), encoding='utf-8')


def ledger_consumidos(plant_code):
    """Set de folios consumidos en limpiezas previas (para la verificación)."""
    return set(_load_ledger().get('consumidos', {}).get(plant_code, {}))


def ledger_pendientes():
    """{'planta': [folios]} de inspecciones que se quedan esperando despacho."""
    return _load_ledger().get('pendientes_ins', {})


# ---------------------------------------------------------------------------
# Aplicar
# ---------------------------------------------------------------------------

def _rewrite_file(x):
    """Re-escibe el archivo quitando solo 'remove_keys' (orden original).

    Las líneas sin folio válido (malformadas) se conservan: no entran en
    ninguna cadena, por lo tanto no se tocan.
    """
    path = Path(x['path'])
    remove_set = set(x['remove_keys'])
    kept_rows = [row for row, key in zip(x['rows'], x['keys']) if key not in remove_set]
    body = [_patch_header_total(x['kind'], x['header'], len(kept_rows))] + kept_rows + ['&&']
    path.write_text(x['nl'].join(body) + x['nl'], encoding='utf-8')
    return len(kept_rows)


def apply_cleanup(plant_codes=None):
    """Ejecuta la limpieza: backup, re-escritura/borrado, ledger. Devuelve resumen."""
    ts = datetime.now().isoformat(timespec='seconds')
    run_dir = BACKUP_DIR / datetime.now().strftime('%Y%m%d_%H%M%S')
    run_dir.mkdir(parents=True, exist_ok=True)

    plan = _compute(plant_codes)
    ledger = _load_ledger()

    summary = {'ts': ts, 'plants': {}, 'backups_kept': [], 'backups_dropped': []}
    for pc, r in plan.items():
        p_summary = {'cadenas': len(r['chain']), 'sospechosos': r['sospechosos'],
                     'pendientes_ins': r['pendientes'],
                     'removed': 0, 'files_modified': 0, 'files_deleted': 0}
        for x in r['files']:
            path = Path(x['path'])
            if not path.exists():
                continue
            # 1) Backup del original ANTES de tocarlo
            bak = run_dir / x['kind'] / path.name
            bak.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(path), str(bak))
            # 2) Modificar o borrar
            if x['will_delete']:
                path.unlink()
                meta = META_DIR / f'{path.name}.json'
                if meta.exists():
                    meta.unlink()
                p_summary['files_deleted'] += 1
            else:
                _rewrite_file(x)
                p_summary['files_modified'] += 1
            p_summary['removed'] += x['removed']
            # 3) Backup: consumido al 100% -> se va; con restos -> se queda
            if x['fully_consumed']:
                bak.unlink(missing_ok=True)
                summary['backups_dropped'].append(path.name)
            else:
                summary['backups_kept'].append(f"{pc}/{path.name}")
        # Ledger
        consumed_map = ledger.setdefault('consumidos', {}).setdefault(pc, {})
        for f in r['chain']:
            consumed_map[f] = ts
        if len(consumed_map) > _CONSUMIDOS_CAP:
            for f, _ in sorted(consumed_map.items(), key=lambda kv: kv[1])[:len(consumed_map) - _CONSUMIDOS_CAP]:
                consumed_map.pop(f, None)
        ledger.setdefault('pendientes_ins', {})[pc] = r['pendientes']
        summary['plants'][pc] = p_summary
    ledger.setdefault('runs', []).append({
        'ts': ts,
        'plants': sorted(plan.keys()),
        'sospechosos': {pc: r['sospechosos'] for pc, r in plan.items() if r['sospechosos']},
        'archivos_borrados': sum(sum(1 for x in r['files'] if x['will_delete']) for r in plan.values()),
    })
    ledger['runs'] = ledger['runs'][-_RUNS_KEPT:]
    _save_ledger(ledger)
    
    # Formato para el frontend
    total_consumidas = sum(p['removed'] for p in summary['plants'].values())
    total_borrados = sum(p['files_deleted'] for p in summary['plants'].values())
    todos_sospechosos = []
    for p in summary['plants'].values():
        todos_sospechosos.extend(p['sospechosos'])
    total_pendientes = sum(len(p['pendientes_ins']) for p in summary['plants'].values())
    
    return {
        'consumidas': total_consumidas,
        'archivos_borrados': total_borrados,
        'sospechosos': todos_sospechosos,
        'pendientes_ins': total_pendientes,
        'backup': str(run_dir) if any(summary['backups_kept']) else '',
        'plants': summary['plants'],
        'ts': ts,
    }
