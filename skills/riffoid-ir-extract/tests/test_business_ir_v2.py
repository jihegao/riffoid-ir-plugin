import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from business_contract import compile_contract
from generate_business_ir_v2_contract import schema_for
from word_facts_to_business_v2 import convert
from create_requirements_review import build

CATALOG = json.loads((ROOT / 'references/simlox-field-catalog.json').read_text(encoding='utf-8'))


def fixture(rows):
    blocks, facts = [], []
    for i, (table, field, entity, value, quote, options) in enumerate(rows):
        block = str(i)
        blocks.append({'id': block, 'text': quote, 'part': 'doc', 'paragraph': i, 'location': '正文'})
        facts.append(dict(table=table, field=field, entity=entity, value=value,
                          evidence=[{'source_id': 'd', 'block_id': block, 'quote': quote}], **options))
    return {'format': 'simlox-word-facts/v2', 'facts': facts}, {'format': 'word-source-inventory/v1',
            'sources': [{'id': 'd', 'name': '样例', 'warnings': [], 'blocks': blocks}]}


class BusinessContractTests(unittest.TestCase):
    def test_catalog_and_generated_schema_cover_every_field(self):
        contract = compile_contract(CATALOG)
        self.assertEqual((len(contract), sum(len(t['fields']) for t in contract.values())), (45, 225))
        schema = schema_for(contract)
        self.assertEqual(schema, json.loads((ROOT / 'references/aircraft-business-ir-v2.schema.json').read_text(encoding='utf-8')))
        self.assertEqual(contract, json.loads((ROOT / 'references/business-ir-v2-field-mapping.json').read_text(encoding='utf-8')))
        import jsonschema
        jsonschema.Draft202012Validator.check_schema(schema)

    def test_all_225_fields_project_to_their_formal_paths(self):
        rows = []
        contract = compile_contract(CATALOG)
        for table in CATALOG['tables']:
            for field in table['fields']:
                numeric = '整数' in field['metadata'] or '小数' in field['metadata']
                rows.append((table['name'], field['name'], '样例对象', 2 if numeric else '样例值',
                             '2' if numeric else '样例值', {'source_value': '2'} if numeric else {}))
        facts, inv = fixture(rows)
        business, ledger = convert(facts, CATALOG, inv)
        self.assertEqual(ledger['summary']['mapped'], 225)
        for table in CATALOG['tables']:
            spec = contract[table['name']]
            record = business['objects'][spec['collection']][0]
            for field in table['fields']:
                self.assertIn(spec['fields'][field['name']]['name'], record['fields'])
        import jsonschema
        jsonschema.validate(business, schema_for(contract))

    def test_projection_conflict_candidate_unit_link_and_evidence(self):
        facts, inv = fixture([
            ('MissionType','MTID','日常','日常','任务类型标识为日常',{}),
            ('MissionType','DURN','日常',2,'2小时',{'unit':'小时','source_value':'2小时'}),
            ('MissionType','DURN','日常',3,'3小时',{'unit':'小时','source_value':'3小时'}),
            ('MissionType','NOS','日常',4,'数量可能为4',{'uncertain':True}),
            ('MissionSystem','MTID','日常配型','日常','任务类型日常',{}),
        ])
        business, ledger = convert(facts, CATALOG, inv)
        mission = business['objects']['mission_types'][0]
        self.assertEqual(mission['fields']['mission_type_id'], '日常')
        self.assertNotIn('duration', mission['fields'])
        self.assertNotIn('standard_aircraft_count', mission['fields'])
        self.assertEqual([x['status'] for x in ledger['fields']], ['mapped','unconfirmed','unconfirmed','unconfirmed','mapped'])
        link = business['objects']['mission_equipment_requirements'][0]['references']['mission_type_id']
        self.assertEqual(link['status'], 'matched_by_value')
        self.assertEqual(link['targets'][0]['record_id'], mission['record_id'])
        self.assertEqual(len(business['review'][0]['candidates']), 2)
        page, _ = build(inv, facts, CATALOG, ledger)
        self.assertIn('正式业务字段已写入', page)
        import jsonschema
        jsonschema.validate(business, schema_for(compile_contract(CATALOG)))
        facts['facts'][0]['evidence'][0]['quote'] = '伪造引文'
        with self.assertRaises(ValueError):
            convert(facts, CATALOG, inv)

    def test_alternative_parent_is_not_asserted(self):
        facts, inv = fixture([
            ('ItemStructure','IID','构型甲','机件','子项机件',{}),
            ('ItemStructure','MID','构型甲','飞机','父项飞机',{}),
            ('ItemStructure','IID','构型乙','机件','子项机件',{}),
            ('ItemStructure','MID','构型乙','系统','父项系统',{'uncertain':True}),
        ])
        business, ledger = convert(facts, CATALOG, inv)
        self.assertTrue(all('parent_materiel_id' not in r['fields'] for r in business['objects']['item_installations']))
        self.assertEqual([e['status'] for e in ledger['fields'] if e['field'] == 'MID'], ['unconfirmed', 'unconfirmed'])

    def test_unverified_numeric_remains_review(self):
        facts, inv = fixture([('MissionType','DURN','M',2,'时长2小时',{})])
        business, ledger = convert(facts, CATALOG, inv)
        self.assertNotIn('duration', business['objects']['mission_types'][0]['fields'])
        self.assertEqual(ledger['fields'][0]['status'], 'unconfirmed')

    def test_time_rate_and_util_units_are_unified_in_business_ir(self):
        facts, inv = fixture([
            ('MissionType', 'DURN', '巡逻A', 120, '任务时长120分钟', {'unit': '分钟', 'source_value': '120分钟'}),
            ('MissionType', 'DURN', '巡逻B', 2, '任务时长2小时', {'unit': '小时', 'source_value': '2小时'}),
            ('MissionType', 'DURN', '巡逻B', 120, '另份文档写120分钟', {'unit': '分钟', 'source_value': '120分钟'}),
            ('Item', 'FRT', '雷达', 0.005, '故障率0.005次/飞行小时', {'unit': '次/飞行小时', 'source_value': '0.005次/飞行小时'}),
            ('Item', 'FRT', '雷达', 5000, '故障率5000次/百万飞行小时', {'unit': '次/百万飞行小时', 'source_value': '5000次/百万飞行小时'}),
            ('SystemDeployment', 'UTIL', 'F35部署', 0.5, '使用强度0.5次/分钟', {'unit': '次/分钟', 'source_value': '0.5次/分钟'}),
            ('MaterielPM', 'PMINT', '定检A', 30, '间隔30天', {'unit': '天', 'source_value': '30天'}),
        ])
        business, ledger = convert(facts, CATALOG, inv)
        missions = {r['source_label']: r for r in business['objects']['mission_types']}
        self.assertEqual(missions['巡逻A']['fields']['duration'], 2)
        self.assertEqual(missions['巡逻A']['units']['duration'], '小时')
        self.assertEqual(missions['巡逻B']['fields']['duration'], 2)
        self.assertEqual(missions['巡逻B']['units']['duration'], '小时')
        radar = business['objects']['items'][0]
        self.assertEqual(radar['fields']['failure_rate'], 5000)
        self.assertEqual(radar['units']['failure_rate'], '每百万飞行小时')
        dep = business['objects']['system_deployments'][0]
        self.assertEqual(dep['fields']['utilization_rate'], 30)
        self.assertEqual(dep['units']['utilization_rate'], '1/小时')
        pm = business['objects']['preventive_maintenance_rules'][0]
        self.assertEqual(pm['fields']['interval'], 30)
        self.assertEqual(pm['units']['interval'], '天')
        # Ledger preserves raw value/unit alongside normalized value/unit.
        first = ledger['fields'][0]
        self.assertEqual((first['value'], first['unit']), (120, '分钟'))
        self.assertEqual((first['normalized_value'], first['normalized_unit']), (2, '小时'))
        import jsonschema
        jsonschema.validate(business, schema_for(compile_contract(CATALOG)))

    def test_unconvertible_unit_on_fixed_hour_field_goes_to_review(self):
        facts, inv = fixture([
            ('MissionType', 'DURN', '长航', 1, '任务时长1个月', {'unit': '个月', 'source_value': '1个月'}),
        ])
        business, ledger = convert(facts, CATALOG, inv)
        self.assertNotIn('duration', business['objects']['mission_types'][0]['fields'])
        self.assertEqual(ledger['fields'][0]['status'], 'unconfirmed')
        self.assertIn('无法无损换算', ledger['fields'][0]['reason'])
        self.assertEqual(len(business['review']), 1)


if __name__ == '__main__':
    unittest.main()
