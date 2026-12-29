"""
parse_cache.py - Caché incremental de archivos parseados (.DES/.INS/.REP/.INT/.DET)

Persiste {ruta_relativa -> {mtime_ns, size, kind, data}} en
<Base>/.data/.meta/verify_file_cache.json para que la verificación (y los
PDFs que la usan) solo re-parsee los archivos cuyo mtime+size cambió; los
demás se restauran desde la caché.

Si el directorio del caché no es escribible (data en solo-lectura, deploy
remoto), degrada a caché solo en memoria sin romper el flujo.
"""
import json
import os
import threading

from dataclasses import asdict

from .des_parser import DESFile, DESPallet
from .ins_parser import INSFile, INSPallet
from .rep_parser import REPFile, REPEntry
from .int_parser import INTFile, INTPallet
from .det_parser import DETFile, DETFolio

_VERSION = 1

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CACHE_FILE = os.path.join(_BASE_DIR, '.data', '.meta', 'verify_file_cache.json')
DEFAULT_RESULT_CACHE_FILE = os.path.join(_BASE_DIR, '.data', '.meta', 'verify_result_cache.json')

# Campos conocidos de cada dataclass (ignora campos nuevos que aparezcan
# después en los parsers: al reconstruir faltan y toman su default).
_PALLET_FIELDS = {
    'des': ('folio_pallet', 'cajas', 'especie', 'pais'),
    'ins': ('folio_pallet', 'cajas'),
    'int': ('folio_pallet', 'cajas', 'especie', 'pais'),
}
_REP_ENTRY_FIELDS = ('marca', 'solicitud', 'folio_pallet', 'cajas', 'especie',
                     'mercado_pais', 'fecha_inspeccion')


def _pick(d, fields):
    return {k: d[k] for k in fields if k in d}


def _serialize(kind, doc):
    """doc (dataclass del parser) -> dict serializable a JSON."""
    if kind == 'det':
        return doc.to_dict()
    return asdict(doc)


def _rebuild(kind, data):
    """Inverso de _serialize: dict del cache -> documento del parser."""
    data = data or {}
    if kind == 'det':
        return DETFile(
            correlativo=data.get('correlativo', ''),
            planta=data.get('planta', ''),
            total=data.get('total', 0),
            folios=[DETFolio(str(f)) for f in data.get('folios', [])],
        )
    if kind == 'des':
        return DESFile(
            planta=data.get('planta', ''),
            correlativo=data.get('correlativo', ''),
            fecha_despacho=data.get('fecha_despacho', ''),
            total_pallets=data.get('total_pallets', 0),
            mercado=data.get('mercado', ''),
            pallets=[DESPallet(**_pick(p, _PALLET_FIELDS['des'])) for p in data.get('pallets', [])],
        )
    if kind == 'ins':
        return INSFile(
            solicitud=data.get('solicitud', ''),
            codigo_planta=data.get('codigo_planta', ''),
            especie=data.get('especie', ''),
            mercado_pais_1=data.get('mercado_pais_1', ''),
            mercado_pais_2=data.get('mercado_pais_2', ''),
            fecha_tentativa=data.get('fecha_tentativa', ''),
            total_pallets=data.get('total_pallets', 0),
            pallets=[INSPallet(**_pick(p, _PALLET_FIELDS['ins'])) for p in data.get('pallets', [])],
        )
    if kind == 'rep':
        return REPFile(
            codigo_planta=data.get('codigo_planta', ''),
            total_pallets=data.get('total_pallets', 0),
            correlativo=data.get('correlativo', ''),
            operaciones=[REPEntry(**_pick(e, _REP_ENTRY_FIELDS)) for e in data.get('operaciones', [])],
        )
    if kind == 'int':
        return INTFile(
            placa_origen=data.get('placa_origen', ''),
            pais_origen=data.get('pais_origen', ''),
            fecha_despacho=data.get('fecha_despacho', ''),
            total_pallets=data.get('total_pallets', 0),
            pallets=[INTPallet(**_pick(p, _PALLET_FIELDS['int'])) for p in data.get('pallets', [])],
            planta=data.get('planta', '000'),
        )
    raise ValueError(f'tipo desconocido para la caché: {kind}')


class ParseCache:
    """Caché incremental de parseo validada por mtime_ns + size.

    Uso típico (ver build_verify_pairs_by_plant):

        cache = ParseCache(data_dir=str(DATA_DIR))
        doc, err = cache.get_doc('des', path, parse_des_file)
        ...
        cache.prune(all_paths)
        cache.commit()
    """

    def __init__(self, cache_file=None, result_cache_file=None, data_dir=None):
        self.cache_file = cache_file or DEFAULT_CACHE_FILE
        self.result_cache_file = result_cache_file or DEFAULT_RESULT_CACHE_FILE
        self.data_dir = data_dir
        self._lock = threading.Lock()
        self._entries = {}
        self._loaded = False
        self._dirty = False
        self._disk_unavailable = False
        # Capa de resultado: última comparación completa + su huella
        self._last_fp = None
        self._last_result = None

    # --- Claves -------------------------------------------------------------

    def _rel_key(self, path):
        """Clave estable: ruta relativa a data_dir con '/', o absoluta si no."""
        if self.data_dir:
            try:
                return os.path.relpath(path, self.data_dir).replace(os.sep, '/')
            except ValueError:  # disco distinto en Windows
                return os.path.abspath(path)
        return os.path.abspath(path)

    # --- Lectura del disco --------------------------------------------------

    def _load_disk(self):
        if self._loaded:
            return
        self._loaded = True
        if not os.path.isfile(self.cache_file):
            return
        try:
            with open(self.cache_file, 'r', encoding='utf-8') as fh:
                raw = json.load(fh)
            if isinstance(raw, dict) and raw.get('version') == _VERSION:
                for key, entry in raw.get('files', {}).items():
                    if isinstance(entry, dict) and 'data' in entry:
                        self._entries[key] = entry
        except Exception:
            self._entries = {}

    # --- Operaciones --------------------------------------------------------

    def get_doc(self, kind, path, parser):
        """Devuelve (doc, error).

        Si el archivo no cambió (mtime_ns+size) y hay entrada válida,
        reconstruye el doc sin leer el disco. Si cambió o no existe la
        entrada, llama a parser(path) y actualiza la caché. Un fallo de
        parseo descarta la entrada (no queda dato stale).
        """
        self._load_disk()
        key = self._rel_key(path)
        try:
            st = os.stat(path)
        except OSError as e:
            return None, str(e)
        mtime_ns, size = st.st_mtime_ns, st.st_size

        with self._lock:
            entry = self._entries.get(key)
            if (entry is not None and entry.get('kind') == kind
                    and entry.get('mtime_ns') == mtime_ns and entry.get('size') == size):
                try:
                    return _rebuild(kind, entry['data']), None
                except Exception:
                    pass  # entrada corrupta -> reparsar

        try:
            doc = parser(path)
        except Exception as e:
            with self._lock:
                self._entries.pop(key, None)
                self._dirty = True
            return None, str(e)

        with self._lock:
            self._entries[key] = {'mtime_ns': mtime_ns, 'size': size,
                                  'kind': kind, 'data': _serialize(kind, doc)}
            self._dirty = True
        return doc, None

    def prune(self, current_paths):
        """Elimina entradas de archivos que ya no existen en data/."""
        with self._lock:
            current = {self._rel_key(p) for p in current_paths}
            stale = [k for k in self._entries if k not in current]
            for k in stale:
                del self._entries[k]
            if stale:
                self._dirty = True

    def commit(self):
        """Persiste a disco de forma atómica. No-op si no hay cambios.

        Si el disco no está disponible (solo-lectura), sigue funcionando
        en memoria y lo vuelve a intentar en el siguiente commit.
        """
        with self._lock:
            if not self._dirty:
                return
            if self._disk_unavailable:
                return
            payload = {'version': _VERSION, 'files': self._entries}
            tmp = self.cache_file + '.tmp'
            try:
                os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)
                with open(tmp, 'w', encoding='utf-8') as fh:
                    json.dump(payload, fh, ensure_ascii=False)
                os.replace(tmp, self.cache_file)
                self._dirty = False
            except OSError:
                self._disk_unavailable = True
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    # --- Capa de resultado (comparación completa) ---------------------------

    def fingerprint(self, paths):
        """Huella sha1 del estado actual de los archivos (path+mtime+size).

        Si ningún archivo cambió desde la última comparación, la huella
        es idénta y la comparación se puede servir desde el cache de
        resultado sin re-parsear ni re-emparejar nada.
        """
        import hashlib
        h = hashlib.sha1()
        for p in sorted(paths):
            key = self._rel_key(p)
            try:
                st = os.stat(p)
                h.update(f'{key}|{st.st_mtime_ns}|{st.st_size}\n'.encode())
            except OSError:
                h.update(f'{key}|MISSING\n'.encode())
        return h.hexdigest()

    def get_result(self, fp):
        """Resultado de la última comparación si `fp` es su huella; None si no."""
        with self._lock:
            if fp == self._last_fp:
                return self._last_result
            self._last_fp = None
            self._last_result = None
        if not os.path.isfile(self.result_cache_file):
            return None
        try:
            with open(self.result_cache_file, 'r', encoding='utf-8') as fh:
                raw = json.load(fh)
            if isinstance(raw, dict) and raw.get('fingerprint') == fp:
                with self._lock:
                    self._last_fp = fp
                    self._last_result = raw.get('result')
                return self._last_result
        except Exception:
            pass
        return None

    def save_result(self, fp, result):
        """Persiste la comparación completa bajo su huella (atómico)."""
        with self._lock:
            self._last_fp = fp
            self._last_result = result
        if self._disk_unavailable:
            return
        tmp = self.result_cache_file + '.tmp'
        try:
            os.makedirs(os.path.dirname(self.result_cache_file), exist_ok=True)
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump({'fingerprint': fp, 'result': result}, fh, ensure_ascii=False)
            os.replace(tmp, self.result_cache_file)
        except OSError:
            self._disk_unavailable = True
            try:
                os.remove(tmp)
            except OSError:
                pass

    def size(self):
        """Número de entradas en la caché (para diagnóstico)."""
        with self._lock:
            return len(self._entries)
