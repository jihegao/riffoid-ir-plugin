import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from simlox_to_business import convert

CATALOG = json.loads((ROOT / 'references' / 'simlox-field-catalog.json').read_text(encoding='utf-8'))


def input_with_all_tables():
    data = {
        'MissionType': {'MTID': 'M1', 'DESCR': 'Patrol', 'DURN': 2, 'NOPER': 0.5, 'NOS': 2, 'MNOS': 1, 'MSUCPT': 0.8},
        'MissionSystem': {'MTID': 'M1', 'SID': 'F35', 'PRI': 1},
        'OperationProfile': {'PRID': 'P1', 'SPRID': 'M1', 'STIM': 8, 'ITYPE': 'SCHEDULED', 'IQTY': 1, 'IPER': 0},
        'Operations': {'USTID': 'U1', 'PRID': 'P1'},
        'Unit': {'UNID': 'U1', 'STID': 'BASE'},
        'System': {'SID': 'F35', 'DESCR': 'Aircraft'},
        'SystemDeployment': {'SID': 'F35', 'USTID': 'U1', 'QTYPS': 2, 'UTIL': 1},
        'Station': {'STID': 'BASE', 'DESCR': 'Base'},
        'Item': {'IID': 'RADAR', 'DESCR': 'Radar', 'TYPE': 'LRU'},
        'ItemStructure': {'IID': 'RADAR', 'MID': 'F35', 'QTYPM': 2, 'NFFF': 0.1},
        'StockAllocation': {'STID': 'BASE', 'IID': 'RADAR', 'ISTOH': 0, 'STSIZ': 3},
        'MissionPreparation': {'MTID': 'M1', 'SID': 'F35', 'STID': 'BASE', 'TID': 'T1', 'DURN': 1},
        'TaskBreakDown': {'TID': 'T1', 'SEQ': 1, 'SUTID': 'STEP', 'DURN': 0.25},
        'FailureMode': {'FMID': 'FM1', 'MID': 'RADAR', 'FRQ': 500, 'OPID': 'FH', 'CRITF': 0.3},
        'TimeDistributions': {'DISTID': 'D1', 'BASED': 'WEIBULL', 'PARAM1': 1.5},
    }
    result = []
    for t in CATALOG['tables']:
        names = [f['name'] for f in t['fields']]
        row = data.get(t['name'], {})
        result.append({'name': t['name'], 'columns': [{'name': n} for n in names],
                       'instances': [{'instance_name': '', 'rows': [[row.get(n) for n in names]]}]})
    return {'model': {'database_version': 'synthetic', 'tables': result}}


def ptr(obj, p):
    for segment in p.lstrip('/').split('/'):
        segment = segment.replace('~1', '/').replace('~0', '~')
        obj = obj[int(segment)] if isinstance(obj, list) else obj[segment]
    return obj


class BusinessTests(unittest.TestCase):
    def test_complete_table_coverage_and_semantic_projection(self):
        source = input_with_all_tables()
        business, ledger = convert(source, 'fixture', CATALOG)
        self.assertEqual(business['version'], 'aircraft-business-ir/v1')
        self.assertEqual(len(ledger['fields']), 225)
        sections = business['payload']['sections']
        m = sections['mission_profile']['collections']['basic_missions'][0]['definition']
        self.assertEqual((m['taskDurationMinutes'], m['advanceNoticeMinutes'], m['equipmentQuantity']), (120, 30, 2))
        self.assertEqual(m['equipmentType'], 'F35')
        self.assertNotIn('minRequiredSorties', m)
        op = sections['mission_profile']['collections']['composite_tasks'][0]['definition']['taskItems'][0]
        self.assertEqual((op['firstWaveTime'], op['dailyRepeatCount']), ('08:00', 1))
        self.assertEqual(len(sections['aircraft']['collections']['assets']), 2)
        self.assertTrue(all(a['definition']['airport_id'] == 'BASE' for a in sections['aircraft']['collections']['assets']))
        self.assertEqual(sections['support_network']['collections']['nodes'][0]['definition']['inventory']['RADAR'], 0)
        self.assertEqual(sections['equipment_tree']['collections']['components'][0]['definition']['quantity'], 2)
        step = sections['support_activities']['collections']['activities'][0]['definition']['jobs'][0]
        self.assertEqual(step['durationMinutes'], 15)
        fm = next(f for f in ledger['fields'] if f['table'] == 'FailureMode' and f['field'] == 'CRITF')
        self.assertEqual((fm['status'], fm['value']), ('source_only', 0.3))
        for f in ledger['fields']:
            for target in f['targets']:
                self.assertIsNotNone(ptr(business, target))
        self.assertEqual(sum(ledger['summary'].values()), 225)

    def test_multiple_mission_types_and_stock_rows_not_collapsed(self):
        source = input_with_all_tables()
        m = next(t for t in source['model']['tables'] if t['name'] == 'MissionSystem')
        m['instances'][0]['rows'].append([{'MTID': 'M1', 'SID': 'F35B', 'PRI': 2}.get(c['name']) for c in m['columns']])
        stock = next(t for t in source['model']['tables'] if t['name'] == 'StockAllocation')
        stock['instances'][0]['rows'].append(stock['instances'][0]['rows'][0][:])
        business, ledger = convert(source, 'fixture', CATALOG)
        sec = business['payload']['sections']
        self.assertNotIn('equipmentType', sec['mission_profile']['collections']['basic_missions'][0]['definition'])
        self.assertNotIn('inventory', sec['support_network']['collections']['nodes'][0]['definition'])
        self.assertTrue(any('多机型' in n for n in ledger['notes']))
        self.assertTrue(any('多条库存' in n for n in ledger['notes']))

    def test_fractional_minute_and_nested_profile_are_not_guessed(self):
        source = input_with_all_tables()
        t = next(t for t in source['model']['tables'] if t['name'] == 'OperationProfile')
        names = [x['name'] for x in t['columns']]
        t['instances'][0]['rows'][0][names.index('STIM')] = 8.001
        business, ledger = convert(source, 'fixture', CATALOG)
        self.assertEqual(business['payload']['sections']['mission_profile']['collections']['composite_tasks'], [])
        self.assertTrue(any('非整数分钟' in n for n in ledger['notes']))

    def test_missing_values_and_unknown_columns_preserved(self):
        source = input_with_all_tables()
        t = source['model']['tables'][0]
        t['columns'].append({'name': 'EXTRA'})
        t['instances'][0]['rows'][0].append({'keep': True})
        _, ledger = convert(source, 'fixture', CATALOG)
        entry = next(f for f in ledger['fields'] if f['field'] == 'EXTRA')
        self.assertEqual(entry['value'], {'keep': True})
        self.assertEqual(entry['status'], 'source_only')
        self.assertTrue(ledger['incomplete'])

    def test_rate_conversion_requires_explicit_clock_and_no_other_modes(self):
        source = input_with_all_tables()
        item = next(t for t in source['model']['tables'] if t['name'] == 'Item')
        names = [x['name'] for x in item['columns']]
        item['instances'][0]['rows'][0][names.index('FRT')] = 500
        item['instances'][0]['rows'][0][names.index('OPID')] = 'FH'
        business, _ = convert(source, 'fixture', CATALOG)
        comp = business['payload']['sections']['equipment_tree']['collections']['components'][0]['definition']
        self.assertNotIn('failure_rate_per_hour', comp)  # failure mode already exists
        mode = next(t for t in source['model']['tables'] if t['name'] == 'FailureMode')
        mode['instances'][0]['rows'] = []
        business, _ = convert(source, 'fixture', CATALOG)
        comp = business['payload']['sections']['equipment_tree']['collections']['components'][0]['definition']
        self.assertEqual(comp['failure_rate_per_hour'], 0.0005)


if __name__ == '__main__':
    unittest.main()
