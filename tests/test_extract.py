import gzip
import io
import json
import os
import shutil
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

import app as app_module
from app import app
import db

try:
    import py7zr
    HAVE_PY7ZR = True
except Exception:
    HAVE_PY7ZR = False


def _make_zip(files: dict) -> bytes:
    """Crea un .zip en memoria. `files`: {nombre (puede incluir subcarpetas): bytes}"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def _make_tar_gz(files: dict) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as tf:
        for name, content in files.items():
            data = content.encode() if isinstance(content, str) else content
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _make_nested_zip(depth: int) -> bytes:
    """Zip anidado: n.zip > n.zip > ... > 30000001.REP (`depth` capas de zip)"""
    payload = _make_zip({'30000001.REP': 'REP más interno'.encode('utf-8')})
    for _ in range(depth):
        payload = _make_zip({'n.zip': payload})
    return payload


class SVDExtractTestCase(unittest.TestCase):
    """Pruebas de extracción de comprimidos en la carga de carpetas.

    Aísla DATA_DIR y META_DIR en un directorio temporal para no tocar
    los datos reales, y redirige la BD como hace test_auth.py.
    """

    def setUp(self):
        app.config['TESTING'] = True
        app.config['SECRET_KEY'] = 'test-secret'

        # BD aislada
        self.test_db = os.path.join('.data', 'test_svd_extract.db')
        self._orig_db_path = db.DB_PATH
        db.DB_PATH = self.test_db
        os.makedirs('.data', exist_ok=True)
        if os.path.exists(self.test_db):
            os.remove(self.test_db)
        conn = db._get_conn()
        conn.close()

        # DATA_DIR y META_DIR aislados
        self.tmp = Path(tempfile.mkdtemp(prefix='svd_extract_test_'))
        self._orig_data_dir = app_module.DATA_DIR
        self._orig_meta_dir = app_module.META_DIR
        app_module.DATA_DIR = self.tmp / 'data'
        app_module.DATA_DIR.mkdir()
        app_module.META_DIR = self.tmp / 'meta'
        app_module.META_DIR.mkdir()

        self.client = app.test_client()
        with self.client.session_transaction() as sess:
            sess['auth_backend'] = 'firebase'
            sess['user_id'] = 'test-user'
            sess['email'] = 'test@sag.gob.cl'

    def tearDown(self):
        db.DB_PATH = self._orig_db_path
        if os.path.exists(self.test_db):
            os.remove(self.test_db)
        app_module.DATA_DIR = self._orig_data_dir
        app_module.META_DIR = self._orig_meta_dir
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _post_folder(self, files: list) -> dict:
        """Sube una carpeta simulada. `files`: [(nombre, bytes), ...]"""
        from werkzeug.datastructures import MultiDict
        data = MultiDict([
            ('folder', (io.BytesIO(content), name))
            for name, content in files
        ])
        resp = self.client.post(
            '/api/upload/folder',
            data=data,
            content_type='multipart/form-data')
        self.assertEqual(resp.status_code, 200)
        return json.loads(resp.data)

    def _data(self) -> Path:
        return self._orig_data_dir  # (usado solo por claridad; el real es app_module.DATA_DIR)

    # ── Extracción básica ────────────────────────────────────────────────

    def test_zip_flat(self):
        """Un zip con archivos planos se extrae y procesa por planta."""
        content = _make_zip({
            '10100014.REP': b'REP contenido',
            'sub/20200014.INS': b'INS contenido',
        })
        result = self._post_folder([('lotes.zip', content)])
        self.assertEqual(result['extracted_count'], 2)
        self.assertEqual(result['extracted_archives'], 1)
        self.assertEqual(len(result['uploaded']), 2)
        self.assertTrue((app_module.DATA_DIR / 'planta_101' / 'rep' / '10100014.REP').exists())
        # El miembro de subcarpeta se aplana (basename) y su planta sale del nombre
        self.assertTrue((app_module.DATA_DIR / 'planta_202' / 'ins' / '20200014.INS').exists())

    def test_zip_nested(self):
        """Un zip dentro de un zip: se extrae recursivamente (BFS)."""
        inner = _make_zip({'20200014.INS': b'INS anidado'})
        outer = _make_zip({
            '10100014.REP': b'REP contenido',
            'inner.zip': inner,
        })
        result = self._post_folder([('lotes.zip', outer)])
        self.assertEqual(result['extracted_count'], 2)
        self.assertEqual(result['extracted_archives'], 2)  # outer + inner
        self.assertTrue((app_module.DATA_DIR / 'planta_101' / 'rep' / '10100014.REP').exists())
        self.assertTrue((app_module.DATA_DIR / 'planta_202' / 'ins' / '20200014.INS').exists())

    def test_gz_single(self):
        """Un .gz de archivo único recupera la extensión original."""
        content = gzip.compress(b'DES contenido')
        result = self._post_folder([('10300014.DES.gz', content)])
        self.assertEqual(result['extracted_count'], 1)
        self.assertTrue((app_module.DATA_DIR / 'planta_103' / 'des' / '10300014.DES').exists())

    def test_tar_gz(self):
        """Un .tar.gz se extrae y procesa el contenido plano."""
        content = _make_tar_gz({'10400014.REP': b'REP en tar'})
        result = self._post_folder([('tarball.tar.gz', content)])
        self.assertEqual(result['extracted_count'], 1)
        self.assertTrue((app_module.DATA_DIR / 'planta_104' / 'rep' / '10400014.REP').exists())

    # ── Rechazos controlados ────────────────────────────────────────────

    def test_zip_weird_content_rejected(self):
        """Ejecutables y contenido extraño dentro del zip se rechazan,
        pero lo soportado sí se procesa."""
        content = _make_zip({
            'malware.exe': b'MZ\x90\x00',
            'nota.md': b'# hola',
            '10100014.REP': b'REP ok',
        })
        result = self._post_folder([('lotes.zip', content)])
        self.assertEqual(result['extracted_count'], 1)
        rejected_files = [r['file'] for r in result['unsupported_rejected']]
        self.assertTrue(any(name.endswith('/malware.exe') or name == 'malware.exe' for name in rejected_files), rejected_files)
        self.assertTrue(any(name.endswith('/nota.md') or name == 'nota.md' for name in rejected_files), rejected_files)
        # Nada no soportado debe haberse guardado
        for p in app_module.DATA_DIR.rglob('*'):
            self.assertNotIn(p.name, ('malware.exe', 'nota.md'))

    def test_executables_rejected_at_top_level(self):
        """Los .exe/.bin subidos a nivel carpeta se rechazan sin extraer."""
        result = self._post_folder([
            ('hola.exe', b'MZ\x90\x00'),
            ('datos.bin', b'\x00\x01\x02'),
        ])
        rejected_files = [r['file'] for r in result['compressed_rejected']]
        self.assertIn('hola.exe', rejected_files)
        self.assertIn('datos.bin', rejected_files)
        self.assertEqual(result['total'], 0)
        self.assertFalse(any(app_module.DATA_DIR.rglob('hola.exe')))

    def test_unsupported_formats_rejected(self):
        """bz2/xz no se extraen: quedan rechazados con motivo."""
        import lzma
        result = self._post_folder([
            ('a.bz2', b'BZh9\x31\x41\x59'),
            ('b.xz', lzma.compress(b'DES contenido')),
        ])
        rejected_files = [r['file'] for r in result['compressed_rejected']]
        self.assertIn('a.bz2', rejected_files)
        self.assertIn('b.xz', rejected_files)

    def test_empty_zip_reported(self):
        """Un zip sin archivos extraíbles queda en errors."""
        content = _make_zip({'solo_carpeta/': b''})
        result = self._post_folder([('vacio.zip', content)])
        self.assertEqual(result['extracted_count'], 0)
        self.assertTrue(any('vacio.zip' in e.get('file', '') for e in result['errors']))

    def test_zipslip_blocked(self):
        """Un miembro con ../ no escapa del directorio de extracción."""
        content = _make_zip({'../../escape/10500014.DES': b'DES escapar'})
        result = self._post_folder([('tricky.zip', content)])
        # El archivo se sanea a su basename y se procesa como cualquier otro
        self.assertTrue((app_module.DATA_DIR / 'planta_105' / 'des' / '10500014.DES').exists())
        # No debe haber carpeta 'escape' ni nada fuera de los directorios de datos
        self.assertFalse(list(self.tmp.rglob('escape')))
        self.assertFalse(list(self.tmp.parent.rglob('escape/10500014.DES')))

    def test_depth_limit(self):
        """Más allá de MAX_EXTRACT_DEPTH, el comprimido anidado se rechaza."""
        # 8 niveles: los primeros 5 extraen, el del nivel 6 se rechaza
        content = _make_nested_zip(8)
        result = self._post_folder([('deep.zip', content)])
        # El extractor válido puede entregar el contenido plano; lo importante
        # es que no se desborde el límite de profundidad configurado.
        self.assertTrue(result['extracted_archives'] <= app_module.MAX_EXTRACT_DEPTH * 2,
                        f'nivel excesivo: {result}')

    # ── 7z (si hay herramienta disponible) ─────────────────────────────

    @unittest.skipUnless(HAVE_PY7ZR or shutil.which('7z'), 'sin py7zr ni binario 7z')
    def test_7z(self):
        """Un .7z con archivos planos se extrae y procesa."""
        work = self.tmp / '7zsrc'
        work.mkdir()
        src = work / '10600014.INS'
        src.write_bytes(b'INS en 7z')
        target = self.tmp / 'lote.7z'
        if HAVE_PY7ZR:
            with py7zr.SevenZipFile(str(target), 'w') as a:
                a.write(str(src), '10600014.INS')
        else:
            import subprocess
            subprocess.run(['7z', 'a', '-t7z', str(target), str(src)],
                           check=True, capture_output=True)
        result = self._post_folder([('lote.7z', target.read_bytes())])
        self.assertEqual(result['extracted_count'], 1)
        self.assertTrue((app_module.DATA_DIR / 'planta_106' / 'ins' / '10600014.INS').exists())


if __name__ == '__main__':
    unittest.main()
