#!/usr/bin/env python3
"""Extract native SIMLOX JSON to a lossless, source-linked review report.

The report is not Business IR; the agent must interpret and map its contents.
"""
import argparse
import json
from pathlib import Path
import re
import sys


def extract(document, source, catalog):
    model = document.get('model')
    if not isinstance(model, dict) or not isinstance(model.get('tables'), list):
        raise ValueError('expected model.tables array')
    index = {t['name']: t for t in catalog['tables']}
    result = {'format': 'simlox-extraction-report/v1', 'source': str(source),
              'database_version': model.get('database_version'), 'tables': [], 'diagnostics': []}
    for ti, table in enumerate(model['tables']):
        if not isinstance(table, dict) or not isinstance(table.get('name'), str):
            raise ValueError(f'model.tables[{ti}] has no table name')
        name = table['name']
        columns = table.get('columns')
        instances = table.get('instances')
        if not isinstance(columns, list) or not isinstance(instances, list):
            raise ValueError(f'{name}: columns and instances must be arrays')
        names = [c.get('name') if isinstance(c, dict) else None for c in columns]
        if any(not isinstance(n, str) or not n for n in names) or len(set(names)) != len(names):
            raise ValueError(f'{name}: columns must have distinct names')
        spec = index.get(name)
        known = {f['name']: f for f in spec['fields']} if spec else {}
        extracted_table = {'name': name, 'source_path': f'$.model.tables[{ti}]',
                           'catalog_status': 'documented' if spec else 'outside_catalog',
                           'columns': columns, 'instances': []}
        if spec:
            extracted_table['grain'] = spec['grain']
            extracted_table['relationship'] = spec['relationship']
            extracted_table['absent_catalog_fields'] = [n for n in known if n not in names]
        for ii, instance in enumerate(instances):
            if not isinstance(instance, dict) or not isinstance(instance.get('rows'), list):
                raise ValueError(f'{name}: instances[{ii}].rows must be an array')
            group = {'instance_name': instance.get('instance_name'), 'rows': []}
            for ri, row in enumerate(instance['rows']):
                if not isinstance(row, list):
                    raise ValueError(f'{name}: row {ri} must be an array')
                if len(row) != len(names):
                    raise ValueError(f'{name}: row {ri} has {len(row)} values for {len(names)} columns')
                fields = []
                for ci, (field, value) in enumerate(zip(names, row)):
                    item = {'name': field, 'value': value, 'state': 'null' if value is None else 'present',
                            'source_path': f'$.model.tables[{ti}].instances[{ii}].rows[{ri}][{ci}]',
                            'column_index': ci}
                    if field in known:
                        item.update({'catalog_status': 'documented', 'meaning': known[field]['meaning'],
                                     'metadata': known[field]['metadata']})
                    else:
                        item['catalog_status'] = 'outside_catalog'
                    fields.append(item)
                group['rows'].append({'row_index': ri, 'fields': fields})
            extracted_table['instances'].append(group)
        result['tables'].append(extracted_table)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='native JSON containing model.tables')
    parser.add_argument('--output', type=Path, required=True, help='separate extraction report JSON')
    args = parser.parse_args()
    try:
        if args.input.resolve() == args.output.resolve():
            raise ValueError('output must differ from input')
        catalog_path = Path(__file__).resolve().parent.parent / 'references' / 'simlox-field-catalog.json'
        catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
        document = json.loads(args.input.read_text(encoding='utf-8-sig'))
        result = extract(document, args.input, catalog)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f"Extracted {len(result['tables'])} tables to {args.output}; report is not Business IR")
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f'extraction failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
