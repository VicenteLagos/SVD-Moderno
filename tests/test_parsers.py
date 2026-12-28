import os
import tempfile
import unittest

from parsers.des_parser import parse_des_file
from parsers.ins_parser import parse_ins_file
from parsers.rep_parser import parse_rep_file
from parsers.int_parser import parse_int_file
from parsers.det_parser import parse_det_file
from parsers.planta_helper import extract_planta_code


class SAGFlatParserTestCase(unittest.TestCase):
    def test_des_fixed_width_pallet_fields(self):
        row = '2650003213' + '0104' + '10310300' + '3360'
        content = '0248330202612090020\n' + row + '\n&&\n'
        fd, path = tempfile.mkstemp(suffix='.DES')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(content)
            des = parse_des_file(path)
            self.assertEqual(des.mercado, '330')
            self.assertEqual(des.fecha_despacho, '20261209')
            self.assertEqual(len(des.pallets), 1)
            p = des.pallets[0]
            self.assertEqual(p.folio_pallet, '2650003213')
            self.assertEqual(p.cajas, 104)
            self.assertEqual(p.especie, '10310300')
            self.assertEqual(p.pais, '3360')
        finally:
            os.unlink(path)

    def test_rep_fixed_width_operations(self):
        header = '01010020'
        entry = 'A12345265000321301041031030033620261209'
        fd, path = tempfile.mkstemp(suffix='.REP')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(header + '\n' + entry + '\n&&\n')
            rep = parse_rep_file(path)
            self.assertEqual(len(rep.operaciones), 1)
            op = rep.operaciones[0]
            self.assertEqual(op.marca, 'A')
            self.assertEqual(op.solicitud, '12345')
            self.assertEqual(op.folio_pallet, '2650003213')
            self.assertEqual(op.cajas, 104)
            self.assertEqual(op.especie, '10310300')
            self.assertEqual(op.mercado_pais, '336')
            self.assertEqual(op.fecha_inspeccion, '20261209')
        finally:
            os.unlink(path)

    def test_int_fixed_width_line(self):
        header = '1234336020261209001'
        pallet = '26500032130104103103003360'
        fd, path = tempfile.mkstemp(suffix='.INT')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(header + pallet + '\n&&\n')
            int_file = parse_int_file(path)
            self.assertEqual(int_file.placa_origen, '1234')
            self.assertEqual(int_file.pais_origen, '3360')
            self.assertEqual(int_file.fecha_despacho, '20261209')
            self.assertEqual(len(int_file.pallets), 1)
            p = int_file.pallets[0]
            self.assertEqual(p.folio_pallet, '2650003213')
            self.assertEqual(p.cajas, 104)
            self.assertEqual(p.especie, '10310300')
            self.assertEqual(p.pais, '3360')
        finally:
            os.unlink(path)

    def test_det_fixed_width_folios(self):
        fd, path = tempfile.mkstemp(suffix='.DET')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write('061300100002\n2650003213\nM090210007\n&&\n')
            det = parse_det_file(path)
            self.assertEqual(det.total, 2)
            self.assertEqual(det.folios[0].folio_pallet, '2650003213')
        finally:
            os.unlink(path)

    def test_ins_fixed_width_header(self):
        # solicitud(5) + planta(4) + especie(8) + mercado1(3) + mercado2(3) + fecha(8) + total(4)
        header = '12345' + '0101' + '10310300' + '336' + '336' + '20261209' + '0001'
        row = '2650003213' + '0104'
        content = header + '\n' + row + '\n&&\n'
        fd, path = tempfile.mkstemp(suffix='.INS')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(content)
            ins = parse_ins_file(path)
            self.assertEqual(ins.solicitud, '12345')
            self.assertEqual(ins.codigo_planta, '0101')
            self.assertEqual(ins.especie, '10310300')
            self.assertEqual(ins.mercado_pais_1, '336')
            self.assertEqual(ins.mercado_pais_2, '336')
            self.assertEqual(ins.fecha_tentativa, '20261209')
            self.assertEqual(len(ins.pallets), 1)
            self.assertEqual(ins.pallets[0].folio_pallet, '2650003213')
            self.assertEqual(ins.pallets[0].cajas, 104)
        finally:
            os.unlink(path)


class SAGPlantaHelperTestCase(unittest.TestCase):
    """Tests for extract_planta_code function."""

    def test_standard_3digit_code(self):
        """Standard 3-digit plant codes (8-digit filename format)."""
        self.assertEqual(extract_planta_code('24800048.DES'), '248')
        self.assertEqual(extract_planta_code('33000001.INS'), '330')
        self.assertEqual(extract_planta_code('91600001.DES.INS'), '916')

    def test_3digit_leading_zero_code(self):
        """3-digit plant code starting with 0, kept as-is (8-digit format)."""
        self.assertEqual(extract_planta_code('02500002.REP'), '025')

    def test_4digit_code_with_leading_zero_returns_first3(self):
        """4-digit plant code: always returns first 3 digits (no stripping)."""
        # New behavior: always returns first 3 digits regardless of leading zeros
        self.assertEqual(extract_planta_code('0140014.DES'), '014')
        self.assertEqual(extract_planta_code('0690069.DES'), '069')

    def test_000_special_case(self):
        """Special case: 000 always maintained as 000."""
        self.assertEqual(extract_planta_code('0001234.DES'), '000')

    def test_fallback_for_other_cases(self):
        """Fallback: codes not fitting standard patterns."""
        self.assertEqual(extract_planta_code('6900014.DES'), '690')
        self.assertEqual(extract_planta_code('140014.DES'), '140')


if __name__ == '__main__':
    unittest.main()
