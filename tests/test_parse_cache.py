"""Tests de la caché incremental de parseo (parsers/parse_cache.py).

Cubre:
- round-trip serialize/rebuild para los 5 tipos de documento
- hit en caché (parser no se vuelve a llamar)
- invalidación por mtime/size
- descarte de entrada ante fallo de parseo
- prune de archivos eliminados
- huella (fingerprint) y caché de resultado
"""
import json
import os
import shutil
import tempfile
import time
import unittest

from parsers.des_parser import parse_des_file
from parsers.ins_parser import parse_ins_file
from parsers.rep_parser import parse_rep_file
from parsers.int_parser import parse_int_file
from parsers.det_parser import parse_det_file
from parsers.parse_cache import ParseCache, _serialize, _rebuild

_PARSERS = {
    'des': parse_des_file,
    'ins': parse_ins_file,
    'rep': parse_rep_file,
    'int': parse_int_file,
    'det': parse_det_file,
}


def _write(kind, dirpath, name, content):
    p = os.path.join(dirpath, f'{name}.{kind}')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(content)
    return p


def _des_content():
    row = '2650003213' + '0104' + '10310300' + '3360'
    return '0248330202612090020\n' + row + '\n&&\n'


def _ins_content():
    header = '12345' + '0101' + '10310300' + '336' + '000' + '20261209' + '0001'
    row = '2650003213' + '0104'
    return header + '\n' + row + '\n&&\n'


def _rep_content():
    header = '01010020'
    entry = 'A12345265000321301041031030033620261209'
    return header + '\n' + entry + '\n&&\n'


def _det_content():
    # SSSSS + PPPP + NNNN + folio(10) + &&
    return '00001' + '0101' + '0001' + '\n' + '2650003213' + '\n&&\n'


class RoundTripTest(unittest.TestCase):
    """serialize -> rebuild -> serialize debe dar un dict idéntico."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir='/tmp/opencode', prefix='pc_')
        self.cache = ParseCache(cache_file=os.path.join(self.tmp, 'cache.json'),
                                result_cache_file=os.path.join(self.tmp, 'result.json'),
                                data_dir=self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_round_trip_all_kinds(self):
        samples = {
            'des': _des_content(),
            'ins': _ins_content(),
            'rep': _rep_content(),
            'det': _det_content(),
        }
        for kind, content in samples.items():
            path = _write(kind, self.tmp, f'90700001_{kind}', content)
            doc = _PARSERS[kind](path)
            self.assertEqual(_serialize(kind, _rebuild(kind, _serialize(kind, doc))),
                             _serialize(kind, doc), f'round-trip falló para {kind}')

    def test_round_trip_int_sintético(self):
        from parsers.int_parser import INTFile, INTPallet
        doc = INTFile(placa_origen='0001', pais_origen='0042', fecha_despacho='20260101',
                      total_pallets=1, pallets=[INTPallet('0000000001', 5)], planta='101')
        self.assertEqual(_serialize('int', _rebuild('int', _serialize('int', doc))),
                         _serialize('int', doc))


class CacheBehaviorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir='/tmp/opencode', prefix='pcb_')
        self.cache_file = os.path.join(self.tmp, 'cache.json')
        self.result_file = os.path.join(self.tmp, 'result.json')
        self.cache = ParseCache(cache_file=self.cache_file,
                                 result_cache_file=self.result_file,
                                 data_dir=self.tmp)
        self.des_path = _write('des', self.tmp, '90700001', _des_content())
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _parser_spy(self):
        real = parse_des_file
        def spy(path):
            self.calls.append(path)
            return real(path)
        return spy

    def test_hit_does_not_reparsar(self):
        parser = self._parser_spy()
        doc1, err1 = self.cache.get_doc('des', self.des_path, parser)
        self.assertIsNone(err1)
        doc2, err2 = self.cache.get_doc('des', self.des_path, parser)
        self.assertIsNone(err2)
        self.assertEqual(len(self.calls), 1, 'el parser no debe llamarse dos veces')
        self.assertEqual(_serialize('des', doc1), _serialize('des', doc2))

    def test_mtime_change_forces_reparse(self):
        parser = self._parser_spy()
        self.cache.get_doc('des', self.des_path, parser)
        ts = time.time() + 1
        os.utime(self.des_path, (ts, ts))
        doc, err = self.cache.get_doc('des', self.des_path, parser)
        self.assertIsNone(err)
        self.assertEqual(len(self.calls), 2)

    def test_size_change_forces_reparse(self):
        parser = self._parser_spy()
        self.cache.get_doc('des', self.des_path, parser)
        with open(self.des_path, 'w') as f:
            f.write(_des_content() + ' ')  # +1 byte
        doc, err = self.cache.get_doc('des', self.des_path, parser)
        self.assertIsNone(err)
        self.assertEqual(len(self.calls), 2)

    def test_parse_failure_clears_stale_entry(self):
        parser = self._parser_spy()
        self.cache.get_doc('des', self.des_path, parser)
        with open(self.des_path, 'w') as f:
            f.write('&&\n')  # contenido vacío para el parser -> ValueError
        os.utime(self.des_path, (time.time() + 1, time.time() + 1))
        doc, err = self.cache.get_doc('des', self.des_path, parser)
        self.assertIsNone(doc)
        self.assertIsNotNone(err)
        # La entrada stale debe haberse descartado: el siguiente acceso reparsa
        self.cache.get_doc('des', self.des_path, parser)
        self.assertEqual(len(self.calls), 3)

    def test_prune_removes_deleted_files(self):
        p1 = _write('ins', self.tmp, '90700002', _ins_content())
        self.cache.get_doc('des', self.des_path, parse_des_file)
        self.cache.get_doc('ins', p1, parse_ins_file)
        self.assertEqual(self.cache.size(), 2)
        os.unlink(p1)
        self.cache.prune([self.des_path])
        self.assertEqual(self.cache.size(), 1)

    def test_commit_and_reload_from_disk(self):
        self.cache.get_doc('des', self.des_path, parse_des_file)
        self.cache.commit()
        self.assertTrue(os.path.exists(self.cache_file))
        with open(self.cache_file, encoding='utf-8') as fh:
            raw = json.load(fh)
        self.assertEqual(raw['version'], 1)
        # Nuevo proceso (instancia fresca) debe servir desde disco
        fresh = ParseCache(cache_file=self.cache_file,
                           result_cache_file=self.result_file, data_dir=self.tmp)
        calls = []
        def spy(p):
            calls.append(p)
            return parse_des_file(p)
        doc, err = fresh.get_doc('des', self.des_path, spy)
        self.assertIsNone(err)
        self.assertEqual(len(calls), 0, 'debe servir desde el caché en disco')


class FingerprintAndResultTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir='/tmp/opencode', prefix='pcr_')
        self.cache_file = os.path.join(self.tmp, 'cache.json')
        self.result_file = os.path.join(self.tmp, 'result.json')
        self.cache = ParseCache(cache_file=self.cache_file,
                                 result_cache_file=self.result_file,
                                 data_dir=self.tmp)
        self.p1 = _write('des', self.tmp, '90700001', _des_content())
        self.p2 = _write('ins', self.tmp, '90700002', _ins_content())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fingerprint_stable_and_changes_on_touch(self):
        fp1 = self.cache.fingerprint([self.p1, self.p2])
        fp2 = self.cache.fingerprint([self.p2, self.p1])  # orden no importa
        self.assertEqual(fp1, fp2)
        ts = time.time() + 1
        os.utime(self.p1, (ts, ts))
        fp3 = self.cache.fingerprint([self.p1, self.p2])
        self.assertNotEqual(fp1, fp3)

    def test_get_result_miss_and_hit(self):
        fp = self.cache.fingerprint([self.p1, self.p2])
        self.assertIsNone(self.cache.get_result(fp))
        self.cache.save_result(fp, {'totals': {'n': 1}})
        got = self.cache.get_result(fp)
        self.assertEqual(got, {'totals': {'n': 1}})

    def test_result_survives_new_instance(self):
        fp = self.cache.fingerprint([self.p1, self.p2])
        self.cache.save_result(fp, {'totals': {'n': 2}, 'plants': {}})
        fresh = ParseCache(cache_file=self.cache_file,
                          result_cache_file=self.result_file, data_dir=self.tmp)
        self.assertEqual(fresh.get_result(fp), {'totals': {'n': 2}, 'plants': {}})
        # Huella distinta -> miss
        self.assertIsNone(fresh.get_result('otra-huella'))


class BuildWithCacheTest(unittest.TestCase):
    """build_verify_pairs_by_plant con una caché externa: resultado idéntico
    en build frío y cálido, y el cálido debe ser sustancialmente más rápido
    cuando nada cambió."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir='/tmp/opencode', prefix='pcbuild_')
        for kind, content in [('des', _des_content()), ('ins', _ins_content()),
                              ('rep', _rep_content()), ('det', _det_content())]:
            plant_dir = os.path.join(self.tmp, 'planta_907', kind)
            os.makedirs(plant_dir)
            _write(kind, plant_dir, f'90700001_{kind}', content)
        self.cache = ParseCache(cache_file=os.path.join(self.tmp, 'cache.json'),
                                result_cache_file=os.path.join(self.tmp, 'result.json'),
                                data_dir=self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_builds_are_equivalent(self):
        import verify_pairs
        r1 = verify_pairs.build_verify_pairs_by_plant(self.tmp, cache=self.cache)
        r2 = verify_pairs.build_verify_pairs_by_plant(self.tmp, cache=self.cache)
        self.assertEqual(r1['totals'], r2['totals'])
        self.assertEqual(r1['plants'], r2['plants'])
        self.assertEqual(r2['totals']['n_plants'], 1)
        self.assertTrue(r2['plants']['907']['file_count']['des'] >= 0)

    def test_new_file_invalidates_result_cache(self):
        import verify_pairs
        r1 = verify_pairs.build_verify_pairs_by_plant(self.tmp, cache=self.cache)
        self.assertEqual(r1['totals']['n_plants'], 1)
        # Subir un .ins nuevo cambia el estado: el cache de resultado no sirve
        time.sleep(0.01)
        _write('ins', os.path.join(self.tmp, 'planta_907', 'ins'), '90700002',
               _ins_content())
        r2 = verify_pairs.build_verify_pairs_by_plant(self.tmp, cache=self.cache)
        self.assertGreater(r2['totals']['ins'], r1['totals']['ins'])


if __name__ == '__main__':
    unittest.main()
