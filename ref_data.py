#!/usr/bin/env python3
"""
ref_data.py - Fuente central de datos de referencia (plantas / especies / países).

Fuente primaria: tablas Turso (ref_plantas, ref_especies, ref_paises).
Respaldo local: db/*.json (mirror que también sirve como seed inicial).

Si Turso no está configurado o falla la red, se cae automáticamente a los
archivos JSON locales para que la app siga funcionando en línea.
"""
import json
import os
import time
from pathlib import Path

import turso

BASE_DIR = Path(__file__).parent
DB_DIR = BASE_DIR / 'db'

FILES = {
    'plantas': 'plantas.json',
    'especies': 'especies.json',
    'paises': 'paises.json',
}
TABLES = {
    'plantas': 'ref_plantas',
    'especies': 'ref_especies',
    'paises': 'ref_paises',
}
KEYS = {
    'plantas':  {'code': 'codigo_planta', 'name': 'nombre_planta'},
    'especies': {'code': 'codigo_especie', 'name': 'nombre_especie'},
    'paises':   {'code': 'cod_pais', 'name': 'nombre_pais'},
}

# Caché con TTL para no pegar a Turso en cada consulta de nombres
_TTL = 120
_cache = {}
_turso_broken_until = 0.0  # no reintentar Turso por 5 min tras un fallo


def available() -> bool:
    """True si Turso está configurado y (recientemente) operativo."""
    try:
        ok = turso.config_ok()
    except Exception:
        return False
    if not ok:
        return False
    return time.time() >= _turso_broken_until


def _mark_broken():
    global _turso_broken_until
    _turso_broken_until = time.time() + 300


def invalidate():
    """Invalida la caché (tras escrituras en la app)."""
    _cache.clear()


def _ensure_tables():
    """Crea las tablas si no existen. Llamarse solo ante fallo 'no such table'."""
    stmts = [
        'CREATE TABLE IF NOT EXISTS ref_plantas (id INTEGER PRIMARY KEY AUTOINCREMENT, codigo TEXT, nombre TEXT);',
        'CREATE TABLE IF NOT EXISTS ref_especies (id INTEGER PRIMARY KEY AUTOINCREMENT, codigo TEXT, condicion TEXT, nombre TEXT);',
        'CREATE TABLE IF NOT EXISTS ref_paises (id INTEGER PRIMARY KEY AUTOINCREMENT, codigo TEXT, nombre TEXT);',
    ]
    turso.execute(stmts)


def _json_path(col):
    return DB_DIR / FILES[col]


def _json_read(col):
    p = _json_path(col)
    if not p.exists():
        return []
    try:
        with open(p, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, IOError):
        return []


def _json_write(col, data):
    p = _json_path(col)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix('.json.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


import os  # noqa: E402  (usado por _json_write)


def _rows_to_items(col, rows):
    """Convierte filas SQL en dicts con las keys originales de los JSON."""
    k = KEYS[col]
    out = []
    for row in rows:
        if col == 'especies':
            # (id, codigo, condicion, nombre)
            out.append({
                k['code']: row[1] or '',
                'condicion_especie': row[2] or '',
                k['name']: row[3] or '',
            })
        else:
            # (id, codigo, nombre)
            out.append({k['code']: row[1] or '', k['name']: row[2] or ''})
    return out


def load(col, use_cache=True) -> list:
    """Devuelve la lista de referencia de la columna (dicts con keys originales).

    Ordena por código para presentar una lista estable en la UI.
    Intenta Turso primero; si falla, usa el mirror JSON local.
    """
    if col not in FILES:
        return []
    if use_cache:
        hit = _cache.get(col)
        if hit and hit[0] > time.time():
            return hit[1]

    data = None
    if available():
        try:
            table = TABLES[col]
            if col == 'especies':
                rows = turso.query(f'SELECT id, codigo, condicion, nombre FROM {table} ORDER BY codigo, condicion;')
            else:
                rows = turso.query(f'SELECT id, codigo, nombre FROM {table} ORDER BY codigo;')
            data = _rows_to_items(col, rows)
        except Exception as e:
            msg = str(e)
            if 'no such table' in msg.lower():
                try:
                    _ensure_tables()
                    data = []
                except Exception:
                    _mark_broken()
            else:
                _mark_broken()
            print(f'[ref_data] Turso no disponible para {col}: {e}')
            data = None

    if data is None:
        data = _json_read(col)

    _cache[col] = (time.time() + _TTL, data)
    return data


def save_all(col, data: list) -> bool:
    """Reemplaza la lista completa (Turso + mirror JSON). True si quedó en Turso."""
    ok = False
    if available():
        try:
            table = TABLES[col]
            turso.execute([f'DELETE FROM {table};'], transaction=False)
            if col == 'especies':
                q = f'INSERT INTO {table} (codigo, condicion, nombre) VALUES (?, ?, ?);'
                args = [[d.get(KEYS[col]['code'], '') or '',
                         str(d.get('condicion_especie', '') or ''),
                         d.get(KEYS[col]['name'], '') or ''] for d in data]
            else:
                q = f'INSERT INTO {table} (codigo, nombre) VALUES (?, ?);'
                args = [[d.get(KEYS[col]['code'], '') or '', d.get(KEYS[col]['name'], '') or ''] for d in data]
            # Lotes de 50 para no exceder el límite de statements por request
            for i in range(0, len(args), 50):
                chunk = args[i:i + 50]
                turso.execute([q] * len(chunk), chunk, transaction=True)
            ok = True
        except Exception as e:
            _mark_broken()
            print(f'[ref_data] No se pudo guardar {col} en Turso: {e}')
    _json_write(col, data)  # el mirror local queda siempre actualizado
    invalidate()
    return ok


def add_item(col, codigo, nombre, condicion=''):
    """Añade un registro a Turso (+ mirror JSON). Devuelve True si quedó en Turso."""
    ok = False
    if available():
        try:
            table = TABLES[col]
            if col == 'especies':
                turso.execute([f'INSERT INTO {table} (codigo, condicion, nombre) VALUES (?, ?, ?);'],
                              [[codigo, condicion, nombre]], transaction=True)
            else:
                turso.execute([f'INSERT INTO {table} (codigo, nombre) VALUES (?, ?);'],
                              [[codigo, nombre]], transaction=True)
            ok = True
        except Exception as e:
            _mark_broken()
            print(f'[ref_data] No se pudo añadir a {col} en Turso: {e}')
    data = load(col, use_cache=False)
    k = KEYS[col]
    item = {k['code']: codigo, k['name']: nombre}
    if col == 'especies':
        item['condicion_especie'] = condicion
    data.append(item)
    _json_write(col, data)
    invalidate()
    return ok


def update_item(col, idx, codigo, nombre, keep_condicion=''):
    """Edita el registro en idx (posición en la lista ordenada de load())."""
    ok = False
    if available():
        try:
            table = TABLES[col]
            if col == 'especies':
                rows = turso.query(f'SELECT id FROM {table} ORDER BY codigo, condicion;')
                rid = rows[idx][0]
                turso.execute([f'UPDATE {table} SET codigo=?, nombre=? WHERE id=?;'],
                              [[codigo, nombre, rid]], transaction=False)
            else:
                rows = turso.query(f'SELECT id FROM {table} ORDER BY codigo;')
                rid = rows[idx][0]
                turso.execute([f'UPDATE {table} SET codigo=?, nombre=? WHERE id=?;'],
                              [[codigo, nombre, rid]], transaction=False)
            ok = True
        except Exception as e:
            _mark_broken()
            print(f'[ref_data] No se pudo editar {col} en Turso: {e}')
    data = load(col, use_cache=False)
    if 0 <= idx < len(data):
        k = KEYS[col]
        data[idx][k['code']] = codigo
        data[idx][k['name']] = nombre
        _json_write(col, data)
    invalidate()
    return ok


def delete_item(col, idx):
    """Elimina el registro en idx (posición en la lista ordenada de load())."""
    ok = False
    if available():
        try:
            table = TABLES[col]
            if col == 'especies':
                rows = turso.query(f'SELECT id FROM {table} ORDER BY codigo, condicion;')
            else:
                rows = turso.query(f'SELECT id FROM {table} ORDER BY codigo;')
            rid = rows[idx][0]
            turso.execute([f'DELETE FROM {table} WHERE id=?;', ], [[rid]], transaction=False)
            ok = True
        except Exception as e:
            _mark_broken()
            print(f'[ref_data] No se pudo borrar de {col} en Turso: {e}')
    data = load(col, use_cache=False)
    if 0 <= idx < len(data):
        data.pop(idx)
        _json_write(col, data)
    invalidate()
    return ok


def seed_from_json():
    """Si las tablas Turso están vacías y los JSON tienen datos, las llena.

    Sirve para el primer arranque: los .json empaquetados con el instalador
    son el seed original; después la fuente de verdad es Turso.
    """
    if not available():
        return False
    try:
        for col in TABLES:
            table = TABLES[col]
            n = turso.query(f'SELECT COUNT(*) FROM {table};')[0][0]
            if n:
                continue
            data = _json_read(col)
            if data:
                save_all(col, data)
                print(f'[ref_data] Se sembraron {len(data)} registros de {col} en Turso')
        return True
    except Exception as e:
        print(f'[ref_data] No se pudo sembrar desde JSON: {e}')
        _mark_broken()
        return False
