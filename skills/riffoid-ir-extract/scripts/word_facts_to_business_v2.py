"""Project evidence-backed Word facts into the complete SIMLOX Business IR contract."""
from collections import defaultdict
import hashlib
import json
import re

from business_contract import compile_contract
from create_requirements_review import build
from group_confirmation_checks import confirmed_column_units, selected_conflicts
from identity_checks import DEFINITIONS, TABLE_TARGETS, TARGETS
from semantic_checks import equivalent, inspect_numeric
from unit_normalization import normalize_field_value


def _id(table, entity):
    return 'record-' + hashlib.sha256((table + '\0' + entity).encode('utf-8')).hexdigest()[:20]


def convert(facts, catalog, inventory):
    if inventory is None:
        raise ValueError('生成 Business IR v2 必须提供 --inventory，以校验来源和用户确认')
    if facts.get('format') != 'simlox-word-facts/v2' and any(facts.get(k) for k in ('field_confirmations', 'identity_confirmations', 'column_confirmations', 'field_selections')):
        raise ValueError('用户确认必须使用 simlox-word-facts/v2 及独立确认来源')
    # Validate all evidence, types, user confirmations and object declarations.
    build(inventory, facts, catalog)
    contract = compile_contract(catalog)
    selections = selected_conflicts(facts, inventory)
    columns = confirmed_column_units(facts, inventory)
    confirmations = {(c['table'], c['field'], c['entity']): c for c in facts.get('field_confirmations', [])}
    groups = defaultdict(list)
    for i, fact in enumerate(facts.get('facts', [])):
        groups[(fact['table'], fact['field'], fact['entity'])].append((i, fact))

    # Alternative parent candidates for the same child must not become an
    # asserted hierarchy merely because one candidate has less uncertainty.
    child_for = {}
    for (table, field, entity), fs in groups.items():
        if table == 'ItemStructure' and field == 'IID' and len(fs) == 1:
            child_for[entity] = fs[0][1].get('value')
    parents = defaultdict(list)
    for (table, field, entity), fs in groups.items():
        if table == 'ItemStructure' and field == 'MID' and entity in child_for:
            parents[str(child_for[entity])].extend((entity, f) for _, f in fs)
    ambiguous = {entity for vals in parents.values()
                 if len({str(f.get('value')) for _, f in vals}) > 1
                 and any(f.get('uncertain') or '候选' in str(f.get('note', '')) for _, f in vals)
                 for entity, _ in vals}

    objects = {spec['collection']: [] for spec in contract.values()}
    records = {}
    for table, _, entity in groups:
        key = (table, entity)
        if key not in records:
            rec = {'record_id': _id(table, entity), 'source_label': entity, 'fields': {}, 'units': {}, 'references': {}}
            records[key] = rec
            objects[contract[table]['collection']].append(rec)
    for declaration in facts.get('entities', []):
        table, entity = declaration['table'], declaration['entity']
        if (table, entity) not in records:
            rec = {'record_id': _id(table, entity), 'source_label': entity, 'fields': {}, 'units': {}, 'references': {}}
            records[(table, entity)] = rec
            objects[contract[table]['collection']].append(rec)
    for collection in objects.values():
        collection.sort(key=lambda x: x['record_id'])

    review, entries = [], []
    for key, values in groups.items():
        table, field, entity = key
        spec = contract[table]['fields'][field]
        rec = records[(table, entity)]
        collection = contract[table]['collection']
        index = objects[collection].index(rec)
        target = '/objects/%s/%d/fields/%s' % (collection, index, spec['name'])
        present = [(i, f) for i, f in values if f.get('state', 'present') == 'present']
        selection = selections.get(key)
        conflict = (bool(present) and len(present) != len(values)) or any(not equivalent(present[0][1], f) for _, f in present[1:])
        reasons = []
        if conflict and not selection:
            reasons.append('同一字段存在不同候选值或缺失声明，尚未确认其含义和取舍')
        if table == 'ItemStructure' and field == 'MID' and entity in ambiguous and not selection:
            reasons.append('同一物项存在不同的候选装用父级，不能自动确定装用关系')
        chosen = []
        for i, fact in values:
            status = 'unconfirmed'
            reason = ''
            norm = None
            if fact.get('state', 'present') == 'explicit_missing':
                status, reason = 'explicit_missing', '来源明确未提供'
            elif selection and i != selection['index']:
                status, reason = 'superseded', '保留来源，用户已选择其他值'
            else:
                confirmed = key in confirmations or i in columns
                numeric = inspect_numeric(fact, [e['quote'] for e in fact['evidence']])
                candidate = fact.get('uncertain') or any(w in str(fact.get('note') or '') for w in ('候选', '待确认', '需确认', '未经确认'))
                if numeric in ('unverified', 'derived_unconfirmed'):
                    candidate = True
                if reasons or (candidate and not confirmed):
                    reason = '; '.join(reasons) or '候选值或数值依据需要确认'
                else:
                    norm = normalize_field_value(fact.get('value'), fact.get('unit'), spec['metadata'])
                    if not norm['ok']:
                        reason = norm['reason']
                    else:
                        status = 'mapped'
                        reason = norm['reason'] or '已写入正式 Business IR 字段'
                        chosen.append((fact, norm))
            entry = {'index': i + 1, 'table': table, 'field': field, 'entity': entity,
                     'value': fact.get('value'), 'unit': fact.get('unit'), 'evidence': fact.get('evidence', []),
                     'status': status, 'targets': [target] if status == 'mapped' else [], 'reason': reason}
            if status == 'mapped' and norm and norm['converted']:
                entry['normalized_value'] = norm['value']
                if norm['unit'] is not None:
                    entry['normalized_unit'] = norm['unit']
            entries.append(entry)
        if chosen:
            first_norm = chosen[0][1]
            value = first_norm['value']
            metadata = spec['metadata']
            if ('整数' in metadata and (isinstance(value, bool) or not isinstance(value, int))) or ('小数' in metadata and (isinstance(value, bool) or not isinstance(value, (int, float)))) or ('文本' in metadata and not isinstance(value, str)):
                raise ValueError(f'{table}.{field}: 值与正式字段类型不符')
            rec['fields'][spec['name']] = value
            norm_unit = first_norm['unit'] or next((n['unit'] for _, n in chosen if n['unit']), None)
            if norm_unit:
                rec['units'][spec['name']] = norm_unit
        pending = [e for e in entries[-len(values):] if e['status'] in ('unconfirmed', 'explicit_missing')]
        if pending:
            review.append({'table': table, 'field': field, 'entity': entity,
                           'reason': '; '.join(dict.fromkeys(e['reason'] for e in pending)),
                           'candidates': [{'value': e['value'], 'unit': e['unit'], 'evidence': e['evidence']} for e in pending]})

    # References never replace the original value; unresolved/ambiguous links
    # remain explicit. Namespaces are defined by the mapping, not fuzzy matching.
    index = defaultdict(list)
    for table, field in DEFINITIONS:
        if table not in contract or field not in contract[table]['fields']:
            continue
        name = contract[table]['fields'][field]['name']
        for rec in objects[contract[table]['collection']]:
            if name in rec['fields']:
                index[(table, field, str(rec['fields'][name]))].append(rec)
    for (table, entity), rec in records.items():
        for field, spec in contract[table]['fields'].items():
            name = spec['name']
            if name not in rec['fields'] or (table, field) in DEFINITIONS:
                continue
            target_types = TABLE_TARGETS.get((table, field), TARGETS.get(field))
            if (table, field) == ('RBDTreeStructure', 'SRBID'):
                target_types = {('RBDSeries', 'RBID'), ('RBDParallel', 'RBID'), ('RBDTree', 'RBID')}
            if (table, field) in {('ItemRepair', 'STID'), ('CMLocation', 'STID'), ('PMLocation', 'STID')}:
                target_types = {('Station', 'STID'), ('StationVariant', 'STVID')}
            if not target_types:
                continue
            found = [(t, r) for t, f in target_types for r in index.get((t, f, str(rec['fields'][name])), [])]
            rec['references'][name] = {
                'status': 'matched_by_value' if len(found) == 1 else ('ambiguous' if found else 'unresolved'),
                'target_tables': sorted({t for t, _ in target_types}),
                'targets': [{'collection': contract[t]['collection'], 'record_id': r['record_id']} for t, r in found],
            }
    summary = {k: sum(e['status'] == k for e in entries) for k in ('mapped', 'unconfirmed', 'explicit_missing', 'superseded')}
    fingerprint = hashlib.sha256(json.dumps(facts, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()
    business = {'version': 'aircraft-business-ir/v2',
                'contract': {'name': 'simlox-2017-business-requirements', 'version': '1.0.0'},
                'objects': objects, 'supplementary_requirements': facts.get('extras', []), 'review': review}
    ledger = {'format': 'word-facts-business-projection/v1', 'business_contract': 'aircraft-business-ir/v2',
              'facts_sha256': fingerprint, 'summary': summary, 'fields': sorted(entries, key=lambda e: e['index']),
              'coverage': {'tables': len(contract), 'fields': sum(len(t['fields']) for t in contract.values()), 'records': len(records)},
              'readiness': {'business_ir': 'draft', 'compiler': False, 'reason': 'v2 为完整业务需求合同，尚未声明兼容 v1 编译器'}}
    return business, ledger
