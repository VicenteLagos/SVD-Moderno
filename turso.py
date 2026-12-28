#!/usr/bin/env python3
"""
turso.py - Cliente mínimo de la API HTTP de Turso (LibSQL).

Solo usa requests. Lee TURSO_TOKEN y TURSO_URL del entorno
(las carga .env.local al arrancar app.py, o startup.py en el .exe).

TURSO_URL entra como libsql://host.region.turso.io y se convierte
a https://host.region.turso.io para la API HTTP.

Formato verificado:
    POST https://<instancia>
    Headers:  Authorization: Bearer <token>
              transaction: immediate   (opcional, para grupos de stmt)
    Body:     {"statements": ["...", "..."], "args": [[...], [...]]}
    Respuesta: {"results": [ [fila1, fila2, ...], ... ]}
"""
import os
import time
import requests


class TursoError(Exception):
    """Error de conexión o de ejecución en la API de Turso."""


_session = requests.Session()


def _base_url() -> str:
    url = os.environ.get('TURSO_URL', '').strip()
    if not url:
        return ''
    if url.startswith('libsql://'):
        url = 'https://' + url[len('libsql://'):]
    elif url.startswith('http://'):
        url = 'https://' + url[len('http://'):]
    elif not url.startswith('https://'):
        return ''
    return url.rstrip('/')


def config_ok() -> bool:
    return bool(_base_url()) and bool(os.environ.get('TURSO_TOKEN', '').strip())


def _headers(transaction: bool = False) -> dict:
    headers = {
        'Authorization': f"Bearer {os.environ.get('TURSO_TOKEN', '').strip()}",
        'Content-Type': 'application/json',
    }
    if transaction:
        headers['transaction'] = 'immediate'
    return headers


def _stmt(sql, params=None):
    """Normaliza un statement al formato v1: str o {'q': ..., 'params': [...]}."""
    if isinstance(sql, dict):
        return sql
    if params:
        return {'q': sql, 'params': list(params)}
    return sql


def execute(statements, args=None, transaction=False, timeout=30):
    """Ejecuta una lista de statements y devuelve la lista de result sets.

    statements: list[str] o list[dict]
    args:       list[list] o None
    """
    base = _base_url()
    if not base:
        raise TursoError('TURSO_URL no está configurado')

    norm = []
    for i, st in enumerate(statements):
        p = args[i] if args and i < len(args) else None
        if isinstance(st, dict):
            norm.append(st)
        elif p is not None:
            norm.append({'q': st, 'params': list(p)})
        else:
            norm.append({'q': st, 'params': []})

    payload = {'statements': norm}
    resp = _session.post(base, json=payload, headers=_headers(transaction), timeout=timeout)
    if resp.status_code >= 400:
        raise TursoError(f'HTTP {resp.status_code} de Turso: {resp.text[:300]}')

    data = resp.json()
    if isinstance(data, dict) and 'error' in data:
        raise TursoError(f"Turso: {data['error']}")

    out = []
    for item in (data if isinstance(data, list) else [data]):
        if isinstance(item, dict) and 'results' in item:
            res = item['results']
            out.append(res['rows'] if isinstance(res, dict) else res)
        else:
            out.append(item)
    return out


def query(sql, *params, timeout=30):
    """Consulta de una sola statement. Devuelve la última fila-set.

    Los parámetros se envían como JSON (str, int, float, bool, None).
    Para datetime, convertir antes a string ISO.
    """
    results = execute([sql], [[p for p in params]] if params else None, timeout=timeout)
    return results[-1] if results else []


def status() -> dict:
    """Diagnóstico rápido para /api/turso/status (no expone el token)."""
    db = _base_url()
    if not config_ok():
        return {'ok': False, 'reason': 'TURSO_TOKEN o TURSO_URL no están en el entorno', 'db': db or '(sin TURSO_URL)'}
    try:
        t0 = time.monotonic()
        results = execute(['SELECT 1 AS ping'])
        ms = int((time.monotonic() - t0) * 1000)
        row = results[0][0] if results and results[0] else None
        return {'ok': True, 'db': db, 'latency_ms': ms, 'ping': row, 'token_env': 'presente'}
    except TursoError as e:
        return {'ok': False, 'reason': str(e), 'db': db}
    except requests.exceptions.RequestException as e:
        return {'ok': False, 'reason': f'fallo de red: {e}', 'db': db}


if __name__ == '__main__':
    import json
    print(json.dumps(status(), indent=2, default=str))
