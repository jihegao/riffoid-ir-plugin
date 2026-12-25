"""Generate the versioned JSON Schema and field map from the checked-in catalog."""
import json
from pathlib import Path
from business_contract import compile_contract


def schema_for(contract):
    collections = {}
    for table, spec in contract.items():
        properties = {}
        for native, field in spec['fields'].items():
            meta = field['metadata']
            kind = 'integer' if '整数' in meta else ('number' if '小数' in meta else 'string')
            properties[field['name']] = {'type': kind, 'description': field['meaning'],
                                         'x-simlox-table': table, 'x-simlox-field': native,
                                         'x-simlox-metadata': meta}
        collections[spec['collection']] = {
            'type': 'array', 'x-simlox-table': table, 'x-record-grain': spec['grain'],
            'x-simlox-relationship': spec['relationship'],
            'items': {'type': 'object', 'additionalProperties': False,
                      'required': ['record_id', 'source_label', 'fields', 'units', 'references'],
                      'properties': {'record_id': {'type': 'string', 'pattern': '^record-[0-9a-f]{20}$'},
                                     'source_label': {'type': 'string', 'minLength': 1},
                                     'fields': {'type': 'object', 'additionalProperties': False, 'properties': properties},
                                     'units': {'type': 'object', 'propertyNames': {'enum': list(properties)}, 'additionalProperties': {'type': 'string'}},
                                     'references': {'type': 'object', 'propertyNames': {'enum': list(properties)}, 'additionalProperties': {
                                         'type': 'object', 'required': ['status', 'target_tables', 'targets'], 'additionalProperties': False,
                                         'properties': {'status': {'enum': ['matched_by_value', 'ambiguous', 'unresolved']},
                                                        'target_tables': {'type': 'array', 'items': {'type': 'string'}},
                                                        'targets': {'type': 'array', 'items': {'type': 'object',
                                                            'required': ['collection', 'record_id'], 'additionalProperties': False,
                                                            'properties': {'collection': {'type': 'string'}, 'record_id': {'type': 'string'}}}}}}}}}}
    return {'$schema': 'https://json-schema.org/draft/2020-12/schema',
            '$id': 'urn:riffoid:aircraft-business-ir:v2', 'title': 'SIMLOX Business IR v2 草稿合同',
            'description': '字段缺失可保留为草稿；schema 合法不代表已确认、引用完整或可以编译。',
            'type': 'object', 'additionalProperties': False,
            'required': ['version', 'contract', 'objects', 'supplementary_requirements', 'review'],
            'properties': {'version': {'const': 'aircraft-business-ir/v2'},
                           'contract': {'type': 'object', 'required': ['name', 'version'], 'additionalProperties': False,
                                        'properties': {'name': {'const': 'simlox-2017-business-requirements'}, 'version': {'const': '1.0.0'}}},
                           'objects': {'type': 'object', 'additionalProperties': False,
                                       'required': list(collections), 'properties': collections},
                           'supplementary_requirements': {'type': 'array', 'items': {'type': 'object'}},
                           'review': {'type': 'array', 'items': {'type': 'object'}}}}


def main():
    root = Path(__file__).resolve().parent.parent
    catalog = json.loads((root / 'references/simlox-field-catalog.json').read_text(encoding='utf-8'))
    contract = compile_contract(catalog)
    for name, value in [('business-ir-v2-field-mapping.json', contract),
                        ('aircraft-business-ir-v2.schema.json', schema_for(contract))]:
        (root / 'references' / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
