#!/usr/bin/env python3
"""Project unambiguous native SIMLOX inputs to a partial Business IR draft.

The companion ledger preserves every source value and identifies projections.
No compiler, plan, runtime, or claim of execution equivalence is involved.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from extract_simlox import extract


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return value


def convert(doc, source, catalog):
    report = extract(doc, source, catalog)
    ledger = {'format': 'simlox-business-projection/v1', 'source': str(source), 'fields': [],
              'notes': [], 'synthetic_ids': [], 'incomplete': True}
    rows, bypath = {}, {}
    for table in report['tables']:
        for group in table['instances']:
            for item in group['rows']:
                row = {}
                for f in item['fields']:
                    entry = {'table': table['name'], 'field': f['name'], 'source_path': f['source_path'],
                             'value': f['value'], 'status': 'source_only' if f['value'] is not None else 'null',
                             'targets': [], 'reason': '未找到可无损确认的投影' if f['value'] is not None else '源值为空'}
                    ledger['fields'].append(entry)
                    bypath[f['source_path']] = entry
                    row[f['name']] = f
                rows.setdefault(table['name'], []).append(row)

    def value(row, name):
        return row.get(name, {}).get('value')

    def mark(row, name, path, rule='直接映射'):
        field = row.get(name)
        if field is None or field['value'] is None:
            return
        e = bypath[field['source_path']]
        e['status'] = 'mapped'
        e['reason'] = rule
        if path not in e['targets']:
            e['targets'].append(path)

    def note(message):
        if message not in ledger['notes']:
            ledger['notes'].append(message)

    def section(name, collections=()):
        out = {'properties': {}, 'collections': {k: [] for k in collections}}
        sections[name] = out
        return out

    business = {'version': 'aircraft-business-ir/v1', 'payload': {'semantic_profile': 'legacy-minute-v1', 'sections': {}}}
    sections = business['payload']['sections']
    profile = section('mission_profile', ('basic_missions', 'composite_tasks', 'mission_calendar', 'mission_phases', 'airports'))
    aircraft = section('aircraft', ('assets',))
    equipment = section('equipment_tree', ('components',))
    network = section('support_network', ('nodes',))
    activities = section('support_activities', ('activities',))
    time = section('time')

    def add(section_name, collection, identity, definition):
        coll = sections[section_name]['collections'][collection]
        canonical = f'{section_name}.{collection}[{len(coll)}]'
        coll.append({'business_id': str(identity), 'source_path': canonical, 'definition': definition})
        return f'/payload/sections/{section_name}/collections/{collection}/{len(coll)-1}/definition'

    def mapping(row, src, dest, key, target, factor=1):
        v = value(row, src)
        if v is None:
            return
        if factor != 1:
            v = number(v)
            if v is None:
                note(f'{src}: 非数值，未进行单位转换')
                return
            v *= factor
        dest[key] = v
        mark(row, src, target + '/' + key, '小时乘以60' if factor == 60 else '直接映射')

    controls = rows.get('Control', [])
    if len(controls) == 1:
        ctl = controls[0]
        v = number(value(ctl, 'SIMPE'))
        if v is not None and v >= 0:
            time['properties']['duration_minutes'] = v * 60
            profile['properties']['duration_minutes'] = v * 60
            mark(ctl, 'SIMPE', '/payload/sections/time/properties/duration_minutes', '小时乘以60')
            mark(ctl, 'SIMPE', '/payload/sections/mission_profile/properties/duration_minutes', '小时乘以60')
    elif len(controls) > 1:
        note('多个 Control 记录：未选择仿真时长')

    # Preserve mission-system alternatives; only project equipment type if unique.
    ms = {}
    for row in rows.get('MissionSystem', []):
        ms.setdefault(value(row, 'MTID'), []).append(row)
    missions = {}
    mission_counts = {}
    for row in rows.get('MissionType', []):
        mid = value(row, 'MTID'); mission_counts[mid] = mission_counts.get(mid, 0) + 1
    for row in rows.get('MissionType', []):
        mid = value(row, 'MTID')
        if not isinstance(mid, str) or not mid or mission_counts[mid] != 1:
            note('MissionType 缺少唯一 MTID；相关任务未投影')
            continue
        d = {'id': mid, 'missionId': mid}
        p = add('mission_profile', 'basic_missions', mid, d)
        mark(row, 'MTID', p + '/id'); mark(row, 'MTID', p + '/missionId')
        for a, b, factor in [('DESCR', 'name', 1), ('DURN', 'taskDurationMinutes', 60),
                             ('NOPER', 'advanceNoticeMinutes', 60), ('NOS', 'equipmentQuantity', 1),
                             ('MSUCPT', 'successPoint', 1)]:
            mapping(row, a, d, b, p, factor)
        options = ms.get(mid, [])
        if len(options) == 1 and value(options[0], 'SID'):
            d['equipmentType'] = value(options[0], 'SID')
            mark(options[0], 'SID', p + '/equipmentType')
            mark(options[0], 'MTID', p + '/missionId', '关联 MissionType.MTID')
        elif len(options) > 1:
            note(f'{mid}: 多机型/优先级无法无损放入单一 equipmentType，保留来源')
        # MNOS (minimum equipment) is not assumed equivalent to minimum sorties.
        if value(row, 'MNOS') is not None:
            note(f'{mid}: MNOS 的最低装备数与 minRequiredSorties 口径需确认')
        missions[mid] = (row, d)

    # Only a single, fixed, non-repeating trigger is unambiguous without
    # interpreting nested profiles or random/regenerative scheduling.
    op_profiles = {}
    for row in rows.get('OperationProfile', []):
        op_profiles.setdefault(value(row, 'PRID'), []).append(row)
    for prid, group in op_profiles.items():
        if len(group) != 1:
            note(f'剖面 {prid}: 多条触发或嵌套需人工解析'); continue
        row = group[0]
        mid = value(row, 'SPRID'); start = number(value(row, 'STIM'))
        count, period, kind = value(row, 'IQTY'), value(row, 'IPER'), value(row, 'ITYPE')
        if (mid not in missions or not isinstance(prid, str) or not prid or start is None or start < 0
                or not isinstance(kind, str) or kind.upper() != 'SCHEDULED' or count != 1
                or period not in (None, 0) or value(row, 'IQTYD') not in (None, '')):
            note(f'剖面 {prid}: 非单次固定触发或信息不完整，保留原文'); continue
        minutes = start * 60
        if abs(minutes - round(minutes)) > 1e-9:
            note(f'剖面 {prid}: 起始时间非整数分钟，未擅自舍入'); continue
        minutes = int(round(minutes)); day, tod = divmod(minutes, 1440)
        item = {'id': f'{prid}:1', 'basicMissionId': mid,
                'firstWaveTime': f'{tod // 60:02d}:{tod % 60:02d}', 'dailyRepeatCount': 1}
        d = {'id': prid, 'taskItems': [item]}
        p = add('mission_profile', 'composite_tasks', prid, d)
        for f, dest in [('PRID', '/id'), ('SPRID', '/taskItems/0/basicMissionId'),
                        ('STIM', '/taskItems/0/firstWaveTime'), ('IQTY', '/taskItems/0/dailyRepeatCount')]:
            mark(row, f, p + dest, '单次固定触发转换')
        mark(row, 'ITYPE', p + '/taskItems/0/firstWaveTime', '仅接受 SCHEDULED')
        cal = {'day_index': day+1, 'composite_task_id': prid}
        cp = add('mission_profile', 'mission_calendar', f'{prid}:day-{day+1}', cal)
        mark(row, 'STIM', cp + '/day_index', '小时转分钟后按24小时划分日期，day_index从1开始')
        mark(row, 'PRID', cp + '/composite_task_id')
        note(f'剖面 {prid}: Operations 单位/站点分派需保留并复核')

    # Stations: identity/name and in-hand stocks only, preserving other stock policy.
    nodes = {}
    for row in rows.get('Station', []):
        sid = value(row, 'STID')
        if not isinstance(sid, str) or not sid or sid in nodes:
            note('Station 缺少唯一 STID；相关站点未投影')
            continue
        d = {'id': sid}
        p = add('support_network', 'nodes', sid, d)
        mark(row, 'STID', p + '/id')
        mapping(row, 'DESCR', d, 'name', p)
        nodes[sid] = (row, d, p)
    stocks = {}
    for row in rows.get('StockAllocation', []):
        sid, iid, q = value(row, 'STID'), value(row, 'IID'), number(value(row, 'ISTOH'))
        if sid in nodes and isinstance(iid, str) and iid and q is not None and q >= 0:
            stocks.setdefault((sid, iid), []).append(row)
    for (sid, iid), group in stocks.items():
        if len(group) != 1:
            note(f'{sid}/{iid}: 多条库存记录含配置点，未擅自合并')
            continue
        row = group[0]; _, d, p = nodes[sid]
        d.setdefault('inventory', {})[iid] = value(row, 'ISTOH')
        target = p + '/inventory/' + iid.replace('~', '~0').replace('/', '~1')
        for key in ('STID', 'IID', 'ISTOH'):
            mark(row, key, target, '站点与物料关联的在手库存')

    units = {}
    for row in rows.get('Unit', []):
        uid = value(row, 'UNID')
        units.setdefault(uid, []).append(row)
    systems = {}
    for row in rows.get('System', []):
        systems.setdefault(value(row, 'SID'), []).append(row)
    for dep_index, row in enumerate(rows.get('SystemDeployment', [])):
        sid, owner, qty = value(row, 'SID'), value(row, 'USTID'), number(value(row, 'QTYPS'))
        if not isinstance(sid, str) or not sid or qty is None or qty < 0 or int(qty) != qty or qty > 10000:
            note('SystemDeployment 缺少有效系统或数量，未展开'); continue
        owners = units.get(owner, [])
        station = value(owners[0], 'STID') if len(owners) == 1 else (owner if owner in nodes else None)
        if len(owners) > 1:
            note(f'{owner}: 多个 Unit 同名，未推定基地')
        for n in range(int(qty)):
            tail = f'synthetic-{sid}-{dep_index+1:03d}-{n+1:03d}'
            d = {'tail_number': tail, 'aircraft_type': sid, 'model': sid}
            if station:
                d['airport_id'] = station
            p = add('aircraft', 'assets', tail, d)
            ledger['synthetic_ids'].append({'target': p + '/tail_number', 'value': tail, 'reason': '部署仅提供数量，合成标识'})
            mark(row, 'SID', p + '/aircraft_type'); mark(row, 'SID', p + '/model')
            mark(row, 'QTYPS', p + '/tail_number', '按部署数量展开，非原生尾号')
            if station:
                mark(row, 'USTID', p + '/airport_id', '解析 Unit.STID 或直接站点')
                if len(owners) == 1:
                    mark(owners[0], 'UNID', p + '/airport_id', '匹配部署单位')
                    mark(owners[0], 'STID', p + '/airport_id')
        if int(qty):
            note('部署未提供真实尾号或初始可用状态；生成的尾号为合成标识，状态未推断')
    if aircraft['collections']['assets']:
        aircraft['properties']['fleet_count'] = len(aircraft['collections']['assets'])
        aircraft['properties']['models'] = list(dict.fromkeys(x['definition']['model'] for x in aircraft['collections']['assets']))

    # Direct material groups where parent and quantity can be identified without flattening ambiguity.
    items = {}
    for row in rows.get('Item', []):
        items.setdefault(value(row, 'IID'), []).append(row)
    group_counts = {}
    for row in rows.get('ItemStructure', []):
        key = (value(row, 'MID'), value(row, 'IID'))
        group_counts[key] = group_counts.get(key, 0) + 1
    for row in rows.get('ItemStructure', []):
        iid, parent, qty = value(row, 'IID'), value(row, 'MID'), number(value(row, 'QTYPM'))
        matches = items.get(iid, [])
        if len(matches) != 1 or parent not in systems or len(systems[parent]) != 1 or qty is None or qty < 1 or int(qty) != qty or group_counts[(parent, iid)] != 1:
            continue
        gid = f'{parent}/{iid}'
        item = matches[0]
        d = {'id': gid, 'component_type_id': iid, 'aircraft_model': parent, 'quantity': int(qty), 'product_id': iid}
        p = add('equipment_tree', 'components', gid, d)
        for field, target in [('IID', '/product_id'), ('MID', '/aircraft_model'), ('QTYPM', '/quantity')]: mark(row, field, p + target)
        mark(item, 'IID', p + '/component_type_id'); mark(item, 'IID', p + '/product_id')
        mapping(item, 'DESCR', d, 'product_name', p)
        rate, clock = number(value(item, 'FRT')), value(item, 'OPID')
        other_rates = [r for r in rows.get('ItemFailureRate', []) if value(r, 'IID') == iid]
        modes = [r for r in rows.get('FailureMode', []) if value(r, 'MID') == iid]
        if (rate is not None and rate >= 0 and isinstance(clock, str)
                and clock.upper() in ('FH', 'FLIGHT_HOUR', 'FLIGHT_HOURS') and not other_rates and not modes):
            d['failure_rate_per_hour'] = rate / 1000000
            mark(item, 'FRT', p + '/failure_rate_per_hour', '每百万飞行小时故障率除以1000000')
            mark(item, 'OPID', p + '/failure_rate_per_hour', '确认故障率计量基准为飞行小时')
        elif rate is not None:
            note(f'{iid}: 故障率存在其他模式/计量基准或时钟含义不明，未合并为单一故障率')
        # TYPE is a native enum; don't silently equate it with a target enum.

    # Activity/steps: preserve task order only when SEQ is unique and numeric.
    task_rows = {}
    for row in rows.get('TaskBreakDown', []): task_rows.setdefault(value(row, 'TID'), []).append(row)
    if rows.get('MissionTurnround'):
        note('MissionTurnround 与目标阶段的对应关系需要确认，未擅自映射为航后或再次出动')
    for table, phase in [('MissionPreparation', 'preflight')]:
        for idx, row in enumerate(rows.get(table, [])):
            mid, sid, station, tid = (value(row, n) for n in ('MTID', 'SID', 'STID', 'TID'))
            if not all(isinstance(x, str) and x for x in (mid, sid, station)):
                continue
            aid = f'{table}:{mid}:{sid}:{station}:{idx+1}'
            d = {'id': aid, 'operations_phase': phase, 'aircraft_model': sid, 'resource_id': station, 'jobs': []}
            p = add('support_activities', 'activities', aid, d)
            for field, target in [('SID', '/aircraft_model'), ('STID', '/resource_id')]: mark(row, field, p + target)
            mapping(row, 'DURN', d, 'duration_minutes', p, 60)
            steps = task_rows.get(tid, [])
            seqs = [number(value(s, 'SEQ')) for s in steps]
            if steps and (None in seqs or len(set(seqs)) != len(seqs)):
                note(f'{tid}: 步骤序号缺失或重复，未推断顺序'); continue
            previous = None
            for step in sorted(steps, key=lambda s: value(s, 'SEQ')):
                seq = value(step, 'SEQ'); code = f'{tid}:{seq}'
                job = {'activityCode': code, 'predecessors': [previous] if previous else []}
                d['jobs'].append(job); jpath = p + f'/jobs/{len(d["jobs"])-1}'
                mark(step, 'TID', jpath + '/activityCode', '关联活动 TID 并生成步骤 ID')
                mark(step, 'SEQ', jpath + '/activityCode', '按 SEQ 生成步骤 ID 和顺序')
                mark(row, 'TID', jpath + '/activityCode', '活动引用任务步骤')
                mapping(step, 'DURN', job, 'durationMinutes', jpath, 60)
                previous = code
            note(f'{table} 的 MTID={mid} 适用任务关系需复核，未假设 plan_group 匹配')

    # Construct source metadata from the actual projected canonical view; this
    # is not a digest of the native input or a claim that omitted fields map.
    canonical = {'schema_version': 'aircraft-support-v1-input-v1'}
    section('$root')['properties']['schema_version'] = canonical['schema_version']
    for name, content in sections.items():
        if name == '$root':
            continue
        v = dict(content['properties'])
        for collection, entities in content['collections'].items():
            v[collection] = [e['definition'] for e in entities]
        canonical[name] = v
    def digest(obj):
        encoded = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
        return hashlib.sha256(encoded).hexdigest()
    business['payload']['source'] = {'schema_version': canonical['schema_version'], 'canonical_sha256': digest(canonical)}
    business['fingerprint'] = digest({'version': business['version'], 'payload': business['payload']})
    ledger['notes'].append('Business IR source 摘要仅对应已投影的 canonical 草稿；不是原始 SIMLOX 文件摘要。')
    ledger['summary'] = {state: sum(x['status'] == state for x in ledger['fields']) for state in ('mapped', 'source_only', 'null')}
    ledger['notes'].append('草稿不声明完整或可运行；无损表达不了的字段保留在此记录，需确认/人工建模。')
    return business, ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--business', type=Path, required=True)
    parser.add_argument('--ledger', type=Path, required=True)
    args = parser.parse_args()
    try:
        paths = [args.input.resolve(), args.business.resolve(), args.ledger.resolve()]
        if len(set(paths)) != 3:
            raise ValueError('input, business and ledger paths must be distinct')
        source = json.loads(args.input.read_text(encoding='utf-8-sig'))
        catalog = json.loads((Path(__file__).resolve().parent.parent / 'references' / 'simlox-field-catalog.json').read_text(encoding='utf-8'))
        business, ledger = convert(source, args.input, catalog)
        for path, obj in ((args.business, business), (args.ledger, ledger)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'business': str(args.business), 'ledger': str(args.ledger), 'fields': ledger['summary'], 'incomplete': True}, ensure_ascii=False))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f'projection failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
