import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('extract_simlox', ROOT / 'scripts' / 'extract_simlox.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
CATALOG = json.loads((ROOT / 'references' / 'simlox-field-catalog.json').read_text(encoding='utf-8'))


class ExtractionTests(unittest.TestCase):
    def test_catalog_and_every_documented_field_round_trips(self):
        self.assertEqual(len(CATALOG['tables']), 45)
        self.assertEqual(sum(len(t['fields']) for t in CATALOG['tables']), 225)
        tables = []
        expected = {}
        for table in CATALOG['tables']:
            names = [f['name'] for f in table['fields']]
            row = [f"{table['name']}.{name}.sentinel" for name in names]
            tables.append({'name': table['name'], 'columns': [{'name': n} for n in names],
                           'instances': [{'instance_name': 'sample', 'rows': [row]}]})
            expected[table['name']] = dict(zip(names, row))
        report = module.extract({'model': {'database_version': 'fixture', 'tables': tables}}, 'fixture.json', CATALOG)
        self.assertEqual(len(report['tables']), 45)
        for table in report['tables']:
            self.assertFalse(table['absent_catalog_fields'])
            fields = table['instances'][0]['rows'][0]['fields']
            self.assertEqual({f['name']: f['value'] for f in fields}, expected[table['name']])
            self.assertTrue(all(f['source_path'].startswith('$.model.tables[') for f in fields))
            self.assertTrue(all(f['catalog_status'] == 'documented' for f in fields))

    def test_zero_null_unknown_and_absence_are_distinct(self):
        doc = {'model': {'tables': [{'name': 'MissionType', 'columns': [{'name': 'MTID'}, {'name': 'DURN'},
                         {'name': 'NOPER'}, {'name': 'EXTRA'}], 'instances': [{'instance_name': '',
                         'rows': [['M1', 0, None, 'keep']]}]}, {'name': 'Unlisted',
                         'columns': [{'name': 'OTHER'}], 'instances': [{'rows': [[42]]}]}]}}
        report = module.extract(doc, 'source.json', CATALOG)
        table = report['tables'][0]
        fields = {f['name']: f for f in table['instances'][0]['rows'][0]['fields']}
        self.assertEqual(fields['DURN']['value'], 0)
        self.assertEqual(fields['DURN']['state'], 'present')
        self.assertEqual(fields['NOPER']['state'], 'null')
        self.assertEqual(fields['EXTRA']['value'], 'keep')
        self.assertEqual(fields['EXTRA']['catalog_status'], 'outside_catalog')
        self.assertIn('DURND', table['absent_catalog_fields'])
        self.assertEqual(report['tables'][1]['instances'][0]['rows'][0]['fields'][0]['value'], 42)

    def test_invalid_row_does_not_silently_drop_data(self):
        doc = {'model': {'tables': [{'name': 'X', 'columns': [{'name': 'A'}],
                                    'instances': [{'rows': [[1, 2]]}]}]}}
        with self.assertRaisesRegex(ValueError, '2 values for 1 columns'):
            module.extract(doc, 'bad.json', CATALOG)

    def test_semantic_metadata_examples(self):
        t = {v['name']: v for v in CATALOG['tables']}
        fields = lambda table: {f['name']: f for f in t[table]['fields']}
        self.assertIn('小时', fields('MissionType')['DURN']['metadata'])
        self.assertIn('每百万', fields('FailureMode')['FRQ']['metadata'])
        self.assertEqual(fields('TimeDistributions')['BASED']['meaning'], '基础分布')
        self.assertIn('DISTID', [f['name'] for f in t['TimeDistributions']['fields']])
        self.assertIn('MissionType.MTID', t['MissionSystem']['relationship'])


if __name__ == '__main__':
    unittest.main()
