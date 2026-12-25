#!/usr/bin/env python3
"""Project verified multi-Word SIMLOX facts (v1/v2) into an aircraft-business-ir/v1 draft.

Produces:
  1. A partial Business IR draft (fused reliability schema where supported).
  2. A projection ledger separating:
     - mapped fields (with target JSON pointers),
     - source_only / unsupported semantics preserved without silent dropping,
     - readiness diagnostics (missing_required vs optional_not_provided).
"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from semantic_checks import numeric_value, inspect_numeric, equivalent
from group_confirmation_checks import confirmed_column_units, selected_conflicts


def to_hours(value, unit):
    n = numeric_value(value)
    if n is None:
        return None
    f = float(n)
    u = (unit or '').strip().lower()
    if u in ('', '小时', '时', 'h', 'hour', 'hours', '飞行小时', '日历小时'):
        return f
    if u in ('分钟', '分', 'min', 'minutes', '飞行分钟', '日历分钟'):
        return f / 60.0
    if u in ('天', '日', 'd', 'day', 'days'):
        return f * 24.0
    if u in ('秒', 's', 'sec', 'seconds'):
        return f / 3600.0
    return None


def to_minutes(value, unit):
    h = to_hours(value, unit)
    return None if h is None else round(h * 60.0, 6)


def to_int_minutes(value, unit):
    m = to_minutes(value, unit)
    if m is None:
        return None
    if abs(m - round(m)) < 1e-6:
        return int(round(m))
    return m


def digest(obj):
    encoded = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def is_flight_hour_clock(text):
    if not isinstance(text, str):
        return False
    t = text.strip().lower()
    return t in ('fh', 'flight_hour', 'flight_hours', '飞行小时') or '飞行小时' in t


def convert_word_facts(facts_doc, catalog, duration_minutes=None, inventory=None):
    if facts_doc.get('format') not in ('simlox-word-facts/v1', 'simlox-word-facts/v2'):
        raise ValueError('仅支持 simlox-word-facts/v1 或 v2 格式')

    allowed = {(t['name'], f['name']) for t in catalog['tables'] for f in t['fields']}
    raw_facts = facts_doc.get('facts', [])
    # A field confirmation is trusted only after the same source/evidence and
    # user-confirmation validation used by the review page has succeeded.
    if inventory is not None and any(facts_doc.get(k) for k in ('field_confirmations','column_confirmations','field_selections')):
        from create_requirements_review import build
        build(inventory, facts_doc, catalog)
    confirmations = {
        (c['table'], c['field'], c['entity']): c
        for c in facts_doc.get('field_confirmations', [])
        if all(k in c for k in ('table', 'field', 'entity'))
    } if inventory is not None else {}
    confirmed_columns = confirmed_column_units(facts_doc, inventory) if inventory is not None else {}
    selected = selected_conflicts(facts_doc, inventory) if inventory is not None else {}
    # Never silently choose the first of conflicting values for one object.
    values_by_key = defaultdict(list)
    for f in raw_facts:
        if f.get('state','present')=='present':values_by_key[(f.get('table'),f.get('field'),f.get('entity'))].append(f)
    conflicts = {key for key, values in values_by_key.items() if any(not equivalent(values[0],v) for v in values[1:])}

    ledger_entries = []
    by_table_entity = defaultdict(dict)
    skipped_unconfirmed = []
    explicit_missing = []

    for idx, f in enumerate(raw_facts):
        key = (f.get('table'), f.get('field'))
        if key not in allowed:
            raise ValueError(f'事实 {idx+1}: 未知字段 {key}')
        entity = f.get('entity', '')
        state = f.get('state', 'present')
        is_confirmed_override = (f['table'], f['field'], entity) in confirmations or idx in confirmed_columns
        candidate = bool(f.get('uncertain'))
        if f.get('state', 'present') == 'present' and numeric_value(f.get('value')) is not None:
            try:
                numeric_status = inspect_numeric(f, [e.get('quote','') for e in f.get('evidence',[])])
                candidate = candidate or numeric_status == 'derived_unconfirmed'
            except (ValueError, TypeError):
                candidate = True
        # Older facts may record a candidate only in the explanatory note.
        note = str(f.get('note') or '')
        candidate = candidate or any(word in note for word in ('候选', '待确认', '需确认', '未经确认'))
        uncertain = candidate and not is_confirmed_override
        entry = {
            'index': idx + 1,
            'table': f['table'],
            'field': f['field'],
            'entity': entity,
            'value': f.get('value'),
            'unit': f.get('unit'),
            'status': 'source_only',
            'targets': [],
            'reason': '当前 Business IR 未映射或需人工复核',
        }
        ledger_entries.append(entry)
        if state == 'explicit_missing':
            entry['status'] = 'explicit_missing'
            entry['reason'] = '文档明确未提供该字段'
            explicit_missing.append({'table': f['table'], 'field': f['field'], 'entity': entity})
            continue
        selection = selected.get((f['table'],f['field'],entity))
        if selection and idx != selection['index']:
            entry['status'] = 'superseded'
            entry['reason'] = '用户选用其他来源；此值仅在事实中保留备查'
            continue
        if uncertain or ((f['table'],f['field'],entity) in conflicts and not selection):
            entry['status'] = 'unconfirmed'
            entry['reason'] = '同一字段存在冲突值，须明确选择' if (f['table'],f['field'],entity) in conflicts and not selection else '事实处于待确认状态，未自动写入 Business IR'
            skipped_unconfirmed.append({'table': f['table'], 'field': f['field'], 'entity': entity, 'value': f.get('value')})
            continue
        if f['field'] not in by_table_entity[(f['table'], entity)]:
            by_table_entity[(f['table'], entity)][f['field']] = (f, idx)

    def mark(rec, field_name, target_path, reason='直接映射'):
        pair = rec.get(field_name)
        if not pair:
            return
        _, idx = pair
        e = ledger_entries[idx]
        e['status'] = 'mapped'
        e['reason'] = reason
        if target_path and target_path not in e['targets']:
            e['targets'].append(target_path)

    def fval(rec, field_name):
        pair = rec.get(field_name)
        return None if not pair else pair[0].get('value')

    def funit(rec, field_name):
        pair = rec.get(field_name)
        return None if not pair else pair[0].get('unit')

    def table_records(table_name):
        return [(ent, rec) for (tbl, ent), rec in by_table_entity.items() if tbl == table_name]

    notes = []
    synthetic_ids = []
    missing_required = []

    def note(msg):
        if msg not in notes:
            notes.append(msg)

    business = {
        'version': 'aircraft-business-ir/v1',
        'payload': {
            'semantic_profile': 'legacy-minute-v1',
            'sections': {},
        },
    }
    sections = business['payload']['sections']

    def make_section(name, collections=()):
        sec = {'properties': {}, 'collections': {c: [] for c in collections}}
        sections[name] = sec
        return sec

    proj_id = make_section('project_identity')
    proj_id['properties'] = {
        'project_id': 'word-extracted-draft',
        'project_version': '1',
        'scenario_id': 'scenario-1',
        'source_import_id': 'word-facts-projection',
    }
    mission_profile = make_section('mission_profile', ('basic_missions', 'composite_tasks', 'mission_calendar', 'mission_phases', 'airports'))
    aircraft = make_section('aircraft', ('assets',))
    equipment_tree = make_section('equipment_tree', ('components',))
    support_network = make_section('support_network', ('nodes',))
    support_activities = make_section('support_activities', ('activities',))
    time_sec = make_section('time')
    mc_sec = make_section('monte_carlo')
    mc_sec['properties'] = {'sample_count': 1, 'sweep': {}}
    stop_sec = make_section('stop_policy')
    root_sec = make_section('$root')
    root_sec['properties'] = {
        'schema_version': 'aircraft-support-v1-input-v1',
        'operations_support_policy': 'daily-v1',
        'seed': 0,
        'disable_visualization_frames': True,
    }

    def add_entity(sec_name, coll_name, bid, definition):
        coll = sections[sec_name]['collections'][coll_name]
        idx = len(coll)
        coll.append({'business_id': str(bid), 'source_path': f'{sec_name}.{coll_name}[{idx}]', 'definition': definition})
        return f'/payload/sections/{sec_name}/collections/{coll_name}/{idx}/definition', idx

    # 0. Index TimeDistributions so DURND/DIRPD/PMTD can project executable duration_distribution
    time_dists = {}
    dist_family_map = {
        '固定': 'fixed', '固定分布': 'fixed', 'fixed': 'fixed',
        '指数': 'exponential', '指数分布': 'exponential', 'exponential': 'exponential',
        '对数正态': 'lognormal', '对数正态分布': 'lognormal', 'lognormal': 'lognormal',
        '正态': 'normal', '正态分布': 'normal', 'normal': 'normal',
        '威布尔': 'weibull', '威布尔分布': 'weibull', 'weibull': 'weibull',
    }
    for _, rec in table_records('TimeDistributions'):
        dist_id = fval(rec, 'DISTID')
        based = str(fval(rec, 'BASED') or '').strip().lower()
        kind = dist_family_map.get(based)
        p1 = numeric_value(fval(rec, 'PARAM1'))
        p1_u = funit(rec, 'PARAM1')
        p2 = numeric_value(fval(rec, 'PARAM2'))
        if not (dist_id and kind and p1 is not None and p1 > 0):
            continue
        p1_min = to_minutes(p1, p1_u)
        if p1_min is None or p1_min <= 0:
            continue
        dist_spec = None
        if kind == 'fixed':
            dist_spec = {'distribution': 'fixed', 'value_minutes': p1_min, 'timeUnit': 'minute'}
        elif kind == 'exponential':
            dist_spec = {'distribution': 'exponential', 'mean_minutes': p1_min, 'timeUnit': 'minute'}
        elif kind == 'normal' and p2 is not None and p2 >= 0:
            p2_min = to_minutes(p2, p1_u) if p1_u else float(p2)
            if p2_min is not None and p2_min >= 0:
                dist_spec = {'distribution': 'normal', 'mean_minutes': p1_min, 'std_minutes': p2_min, 'timeUnit': 'minute'}
        elif kind == 'lognormal' and p2 is not None and p2 >= 0:
            p2_min = to_minutes(p2, p1_u) if p1_u else float(p2)
            if p2_min is not None and p2_min >= 0:
                dist_spec = {'distribution': 'lognormal', 'mean_minutes': p1_min, 'std_minutes': p2_min, 'timeUnit': 'minute'}
        elif kind == 'weibull' and p2 is not None and p2 > 0:
            p2_min = to_minutes(p2, p1_u) if p1_u else float(p2)
            if p2_min is not None and p2_min > 0:
                dist_spec = {'distribution': 'weibull', 'shape': float(p1), 'scale_minutes': p2_min, 'timeUnit': 'minute'}
        if dist_spec is not None:
            time_dists[dist_id] = (dist_spec, rec)

    def attach_dist(rec, field_name, target_dict, target_path):
        dist_id = fval(rec, field_name)
        if dist_id and dist_id in time_dists:
            spec, drec = time_dists[dist_id]
            target_dict['duration_distribution'] = dict(spec)
            dpath = target_path + '/duration_distribution'
            mark(rec, field_name, dpath, f'关联时间分布 {dist_id}')
            for dfn in ('DISTID', 'BASED', 'PARAM1', 'PARAM2'):
                if fval(drec, dfn) is not None:
                    mark(drec, dfn, dpath, '时间分布参数投影至可执行工期分布')

    # 1. MissionType & MissionSystem
    ms_by_mt = defaultdict(list)
    for _, rec in table_records('MissionSystem'):
        mtid = fval(rec, 'MTID')
        if mtid:
            ms_by_mt[mtid].append(rec)

    missions = {}
    for _, rec in table_records('MissionType'):
        mtid = fval(rec, 'MTID')
        if not isinstance(mtid, str) or not mtid.strip():
            continue
        d = {'id': mtid, 'missionId': mtid}
        p, _ = add_entity('mission_profile', 'basic_missions', mtid, d)
        mark(rec, 'MTID', p + '/id')
        mark(rec, 'MTID', p + '/missionId')
        if fval(rec, 'DESCR') is not None:
            d['name'] = fval(rec, 'DESCR')
            mark(rec, 'DESCR', p + '/name')
        dur = to_int_minutes(fval(rec, 'DURN'), funit(rec, 'DURN'))
        if dur is not None:
            d['taskDurationMinutes'] = dur
            mark(rec, 'DURN', p + '/taskDurationMinutes', '时长换算为分钟')
        else:
            missing_required.append(f'MissionType({mtid}).DURN: 缺少有效任务时长')
        noper = to_int_minutes(fval(rec, 'NOPER'), funit(rec, 'NOPER'))
        if noper is not None:
            d['advanceNoticeMinutes'] = noper
            mark(rec, 'NOPER', p + '/advanceNoticeMinutes', '时长换算为分钟')
        nos = numeric_value(fval(rec, 'NOS'))
        if nos is not None and int(nos) == nos and nos >= 1:
            d['equipmentQuantity'] = int(nos)
            mark(rec, 'NOS', p + '/equipmentQuantity')
        msucpt = numeric_value(fval(rec, 'MSUCPT'))
        if msucpt is not None:
            d['successPoint'] = float(msucpt)
            mark(rec, 'MSUCPT', p + '/successPoint')
        attach_dist(rec, 'DURND', d, p)
        ms_list = ms_by_mt.get(mtid, [])
        if len(ms_list) == 1 and fval(ms_list[0], 'SID'):
            d['equipmentType'] = fval(ms_list[0], 'SID')
            mark(ms_list[0], 'SID', p + '/equipmentType')
            mark(ms_list[0], 'MTID', p + '/missionId', '关联 MissionType.MTID')
        elif len(ms_list) > 1:
            note(f'MissionSystem({mtid}): 存在多个适用机型，未合并为单一 equipmentType')
        missions[mtid] = d

    if not missions:
        missing_required.append('MissionType: 未提取到有效基础任务（至少需要任务标识与任务时长）')

    # 2. OperationProfile -> composite_tasks & mission_calendar
    prid_by_mtid = {}
    horizon_days = max(1, int(duration_minutes) // 1440) if duration_minutes else 1
    for _, rec in table_records('OperationProfile'):
        prid = fval(rec, 'PRID')
        sprid = fval(rec, 'SPRID')
        stim_min = to_int_minutes(fval(rec, 'STIM'), funit(rec, 'STIM'))
        itype = str(fval(rec, 'ITYPE') or '').strip()
        iqty = numeric_value(fval(rec, 'IQTY'))
        if not prid or sprid not in missions or stim_min is None or not isinstance(stim_min, int) or stim_min < 0:
            note(f'OperationProfile({prid}): 触发信息不完整或非整数分钟，保留在台账')
            continue
        if itype.upper() not in ('SCHEDULED', '固定时刻'):
            note(f'OperationProfile({prid}): 触发类型 {itype!r} 非固定时刻，保留在台账')
            continue
        day_offset, tod = divmod(stim_min, 1440)
        repeat_count = int(iqty) if (iqty is not None and int(iqty) == iqty and iqty >= 1) else 1
        item_def = {
            'id': f'{prid}:1',
            'basicMissionId': sprid,
            'basicTaskName': missions[sprid].get('name', sprid),
            'firstWaveTime': f'{tod // 60:02d}:{tod % 60:02d}',
            'dailyRepeatCount': repeat_count,
            'operations_plan_group_id': prid,
        }
        if 'equipmentType' in missions[sprid]:
            item_def['equipmentType'] = missions[sprid]['equipmentType']
        iper_h = to_hours(fval(rec, 'IPER'), funit(rec, 'IPER'))
        if iper_h is not None and iper_h > 0 and repeat_count > 1:
            item_def['intervalHours'] = iper_h
        comp_def = {'id': prid, 'name': prid, 'priority': 1, 'taskItems': [item_def]}
        cp, _ = add_entity('mission_profile', 'composite_tasks', prid, comp_def)
        prid_by_mtid[sprid] = prid
        mark(rec, 'PRID', cp + '/id')
        mark(rec, 'SPRID', cp + '/taskItems/0/basicMissionId')
        mark(rec, 'STIM', cp + '/taskItems/0/firstWaveTime', '小时/分钟换算为 HH:MM')
        mark(rec, 'ITYPE', cp + '/taskItems/0/firstWaveTime', '固定时刻触发')
        mark(rec, 'IQTY', cp + '/taskItems/0/dailyRepeatCount')
        # If IPER == 24h, expand across simulation horizon days (capped to 7 days for daily-v1 calendar).
        start_day = day_offset + 1
        if iper_h is not None and abs(iper_h - 24.0) < 1e-6 and horizon_days > start_day:
            days = list(range(start_day, min(horizon_days, 7) + 1))
            mark(rec, 'IPER', '/payload/sections/mission_profile/collections/mission_calendar', '按 24 小时周期展开每日日历')
        else:
            days = [start_day]
        for d_idx in days:
            cal_def = {'day_index': d_idx, 'composite_task_id': prid}
            cal_p, _ = add_entity('mission_profile', 'mission_calendar', f'{prid}:day-{d_idx}', cal_def)
            mark(rec, 'STIM', cal_p + '/day_index', '按 24 小时划分日历天')
            mark(rec, 'PRID', cal_p + '/composite_task_id')

    # 3. Station, Resource, ResourceAllocation, StockAllocation, StationStructure
    res_types = {}
    for _, rec in table_records('Resource'):
        rid = fval(rec, 'RID')
        if rid:
            res_types[rid] = str(fval(rec, 'TYPE') or '')

    station_nodes = {}
    for _, rec in table_records('Station'):
        stid = fval(rec, 'STID')
        if not isinstance(stid, str) or not stid or stid in station_nodes:
            continue
        nd = {'id': stid, 'name': fval(rec, 'DESCR') or stid, 'personnel_capacity': 0, 'equipment_capacity': 0, 'inventory': {}}
        p, _ = add_entity('support_network', 'nodes', stid, nd)
        mark(rec, 'STID', p + '/id')
        if fval(rec, 'DESCR') is not None:
            mark(rec, 'DESCR', p + '/name')
        station_nodes[stid] = (nd, p)

    if not station_nodes:
        missing_required.append('Station: 未提取到保障站点定义')

    for _, rec in table_records('ResourceAllocation'):
        stid = fval(rec, 'STID')
        rid = fval(rec, 'RID')
        rqty = numeric_value(fval(rec, 'RQTY'))
        if stid in station_nodes and rid and rqty is not None and rqty >= 0:
            nd, p = station_nodes[stid]
            rtype = res_types.get(rid, '')
            if '人员' in rtype or rtype.lower() in ('personnel', 'human', 'crew'):
                nd['personnel_capacity'] += int(rqty) if int(rqty) == rqty else float(rqty)
                for fn in ('STID', 'RID', 'RQTY'):
                    mark(rec, fn, p + '/personnel_capacity', '按人员资源汇总站点容量')
            elif '设备' in rtype or rtype.lower() in ('equipment', 'gse', 'device'):
                nd['equipment_capacity'] += int(rqty) if int(rqty) == rqty else float(rqty)
                for fn in ('STID', 'RID', 'RQTY'):
                    mark(rec, fn, p + '/equipment_capacity', '按设备资源汇总站点容量')

    for _, rec in table_records('StockAllocation'):
        stid = fval(rec, 'STID')
        iid = fval(rec, 'IID')
        istoh = numeric_value(fval(rec, 'ISTOH'))
        ainst = numeric_value(fval(rec, 'AINST'))
        stsiz = numeric_value(fval(rec, 'STSIZ'))
        rosiz = numeric_value(fval(rec, 'ROSIZ'))
        if stid in station_nodes and isinstance(iid, str) and iid and istoh is not None and istoh >= 0:
            nd, p = station_nodes[stid]
            extra_init = int(ainst) if (ainst is not None and int(ainst) == ainst and ainst >= 0) else 0
            base_init = int(istoh) if int(istoh) == istoh else float(istoh)
            nd['inventory'][iid] = base_init + extra_init
            target = p + '/inventory/' + iid.replace('~', '~0').replace('/', '~1')
            for fn in ('STID', 'IID', 'ISTOH'):
                mark(rec, fn, target, '站点初始在手备件库存')
            if ainst is not None and int(ainst) == ainst and ainst >= 0:
                mark(rec, 'AINST', target, '额外初始库存并入期初在手量')
            if (stsiz is not None and int(stsiz) == stsiz and stsiz >= 1
                    and rosiz is not None and int(rosiz) == rosiz and rosiz >= 1):
                pol_target = p + '/stock_policies/' + iid.replace('~', '~0').replace('/', '~1')
                nd.setdefault('stock_policies', {})[iid] = {
                    'stock_size': int(stsiz),
                    'reorder_quantity': int(rosiz),
                    'reorder_point': max(0, int(stsiz) - int(rosiz)),
                }
                mark(rec, 'STSIZ', pol_target + '/stock_size', '库存规模投影为目标库存上限')
                mark(rec, 'ROSIZ', pol_target + '/reorder_quantity', '补货量投影为批量补货数')

    transport_policies = []
    parent_edges = []
    for _, rec in table_records('StationStructure'):
        child_st, parent_st = fval(rec, 'STID'), fval(rec, 'MSTID')
        tfrms_m = to_int_minutes(fval(rec, 'TFRMS'), funit(rec, 'TFRMS'))
        if child_st in station_nodes and parent_st in station_nodes:
            parent_edges.append({'child_node_id': child_st, 'parent_node_id': parent_st})
            if tfrms_m is not None:
                tp_idx = len(transport_policies)
                transport_policies.append({
                    'from_organization_node_id': parent_st,
                    'to_organization_node_id': child_st,
                    'transport_minutes': tfrms_m,
                })
                tp_path = f'/payload/sections/support_network/properties/organization_graph/transport_policies/{tp_idx}'
                mark(rec, 'MSTID', tp_path + '/from_organization_node_id')
                mark(rec, 'STID', tp_path + '/to_organization_node_id')
                mark(rec, 'TFRMS', tp_path + '/transport_minutes', '运输时长换算为分钟')
    if parent_edges or transport_policies:
        support_network['properties']['organization_graph'] = {
            'parent_edges': parent_edges,
            'transport_policies': transport_policies,
        }

    # 4. Pre-index ItemStructure so repair activities can match exact component group IDs
    items_by_iid = {}
    for _, rec in table_records('Item'):
        iid = fval(rec, 'IID')
        if iid:
            items_by_iid[iid] = rec

    comp_meta_by_iid = {}
    for _, rec in table_records('ItemStructure'):
        iid, parent, qty = fval(rec, 'IID'), fval(rec, 'MID'), numeric_value(fval(rec, 'QTYPM'))
        if iid in items_by_iid and parent and qty is not None and int(qty) == qty and qty >= 1:
            comp_meta_by_iid[iid] = (f'{parent}/{iid}', parent, int(qty), rec)

    # 5. Support Activities (Preflight, Relaunch/Postflight, Corrective Repair, Preventive Maintenance)
    steps_by_tid = defaultdict(list)
    for _, rec in table_records('TaskBreakDown'):
        tid = fval(rec, 'TID')
        if tid:
            steps_by_tid[tid].append(rec)

    task_res_by_tid = defaultdict(list)
    for _, rec in table_records('TaskResource'):
        tid = fval(rec, 'TID')
        if tid:
            task_res_by_tid[tid].append(rec)

    subtask_res_by_key = defaultdict(list)
    for _, rec in table_records('SubTaskResource'):
        tid, seq = fval(rec, 'TID'), numeric_value(fval(rec, 'SEQ'))
        if tid and seq is not None:
            subtask_res_by_key[(tid, int(seq))].append(rec)

    def make_step(code, dur_m, stid, tid=None, seq=None, prev_code=None, act_path=''):
        personnel_list = []
        equipment_list = []
        node_equip_cap = station_nodes[stid][0]['equipment_capacity'] if stid in station_nodes else 0
        node_pers_cap = station_nodes[stid][0]['personnel_capacity'] if stid in station_nodes else 0

        res_recs = []
        if tid and seq is not None:
            res_recs.extend(subtask_res_by_key.get((tid, seq), []))
        if tid and seq == 1:
            res_recs.extend(task_res_by_tid.get(tid, []))

        for rrec in res_recs:
            rid = fval(rrec, 'RID')
            qty = numeric_value(fval(rrec, 'QTY'))
            if not rid or qty is None or qty <= 0:
                continue
            q_int = int(qty) if int(qty) == qty else float(qty)
            rtype = res_types.get(rid, '')
            if '人员' in rtype or rtype.lower() in ('personnel', 'human', 'crew'):
                if node_pers_cap >= q_int:
                    personnel_list.append({'professional': rid, 'quantity': q_int})
                    mark(rrec, 'RID', act_path + '/jobs', '映射作业人员需求')
                    mark(rrec, 'QTY', act_path + '/jobs', '映射作业人员数量')
                else:
                    note(f'站点 {stid} 人员容量({node_pers_cap})不足以满足 {rid}({q_int})，未写入步骤占用以防死锁')
            elif '设备' in rtype or rtype.lower() in ('equipment', 'gse', 'device'):
                if node_equip_cap >= q_int:
                    equipment_list.append({'model': rid, 'quantity': q_int})
                    mark(rrec, 'RID', act_path + '/jobs', '映射作业设备需求')
                    mark(rrec, 'QTY', act_path + '/jobs', '映射作业设备数量')
                else:
                    note(f'站点 {stid} 保障设备容量为 {node_equip_cap}（未在 ResourceAllocation 中配置 {rid} 数量），步骤暂设 requiredDevices=0 并保留于台账')

        req_pers = sum(x['quantity'] for x in personnel_list) if personnel_list else 0
        req_dev = sum(x['quantity'] for x in equipment_list) if equipment_list else 0
        return {
            'activityCode': code,
            'durationMinutes': dur_m if dur_m is not None else 0,
            'requiredPersonnel': req_pers,
            'requiredDevices': req_dev,
            'personnel': personnel_list,
            'equipment': equipment_list,
            'spare': [],
            'predecessors': [prev_code] if prev_code else [],
        }

    def build_jobs(tid, stid, fallback_dur_m, fallback_code, act_path):
        jobs = []
        steps = steps_by_tid.get(tid, []) if tid else []
        sortable = []
        for s in steps:
            seq = numeric_value(fval(s, 'SEQ'))
            if seq is not None:
                sortable.append((int(seq), s))
        prev_code = None
        for seq, s in sorted(sortable, key=lambda x: x[0]):
            code = f'{tid}:{seq}'
            dur_m = to_int_minutes(fval(s, 'DURN'), funit(s, 'DURN'))
            job = make_step(code, dur_m, stid, tid=tid, seq=seq, prev_code=prev_code, act_path=act_path)
            jpath = f'{act_path}/jobs/{len(jobs)}'
            jobs.append(job)
            mark(s, 'TID', jpath + '/activityCode')
            mark(s, 'SEQ', jpath + '/activityCode')
            if dur_m is not None:
                mark(s, 'DURN', jpath + '/durationMinutes', '步骤工期换算为分钟')
            attach_dist(s, 'DURND', job, jpath)
            prev_code = code
        if not jobs and fallback_dur_m is not None:
            jobs.append(make_step(fallback_code, fallback_dur_m, stid, act_path=act_path))
        return jobs

    for idx, (_, rec) in enumerate(table_records('MissionPreparation')):
        mtid, sid, stid, tid = fval(rec, 'MTID'), fval(rec, 'SID'), fval(rec, 'STID'), fval(rec, 'TID')
        if not (mtid and sid and stid):
            continue
        aid = f'preflight:{mtid}:{sid}:{stid}:{idx+1}'
        dur_m = to_int_minutes(fval(rec, 'DURN'), funit(rec, 'DURN'))
        plan_group = prid_by_mtid.get(mtid, '')
        ad = {
            'id': aid,
            'name': f'飞行前准备({mtid})',
            'operations_phase': 'preflight',
            'plan_group_id': plan_group,
            'aircraft_model': sid,
            'resource_id': stid,
            'priority': 1,
            'jobs': [],
        }
        if dur_m is not None:
            ad['duration_minutes'] = dur_m
        p, _ = add_entity('support_activities', 'activities', aid, ad)
        ad['jobs'] = build_jobs(tid, stid, dur_m, f'PRE-{mtid}-1', p)
        if tid:
            mark(rec, 'TID', p + '/jobs', '关联作业步骤')
        mark(rec, 'SID', p + '/aircraft_model')
        mark(rec, 'STID', p + '/resource_id')
        if dur_m is not None:
            mark(rec, 'DURN', p + '/duration_minutes', '准备时长换算为分钟')
        attach_dist(rec, 'DURND', ad, p)

    # MissionTurnround -> postflight + relaunch for daily-v1 compatibility
    for idx, (_, rec) in enumerate(table_records('MissionTurnround')):
        mtid, sid, stid, tid = fval(rec, 'MTID'), fval(rec, 'SID'), fval(rec, 'STID'), fval(rec, 'TID')
        if not (mtid and sid and stid):
            continue
        dur_m = to_int_minutes(fval(rec, 'DURN'), funit(rec, 'DURN'))
        plan_group = prid_by_mtid.get(mtid, '')
        for phase, label in (('relaunch', '再次出动准备'), ('postflight', '飞行后保障')):
            aid = f'{phase}:{mtid}:{sid}:{stid}:{idx+1}'
            ad = {
                'id': aid,
                'name': f'{label}({mtid})',
                'operations_phase': phase,
                'plan_group_id': plan_group,
                'aircraft_model': sid,
                'resource_id': stid,
                'priority': 1,
                'jobs': [],
            }
            if dur_m is not None:
                ad['duration_minutes'] = dur_m
            p, _ = add_entity('support_activities', 'activities', aid, ad)
            ad['jobs'] = build_jobs(tid, stid, dur_m, f'{phase.upper()}-{mtid}-1', p)
            mark(rec, 'SID', p + '/aircraft_model', f'MissionTurnround 映射至 {phase}')
            mark(rec, 'STID', p + '/resource_id')
            if dur_m is not None:
                mark(rec, 'DURN', p + '/duration_minutes', '周转时长换算为分钟')
            attach_dist(rec, 'DURND', ad, p)

    # Corrective repair activities per item
    repair_act_by_item = {}
    for idx, (_, rec) in enumerate(table_records('ItemRepair')):
        iid, stid = fval(rec, 'IID'), fval(rec, 'STID')
        dirpt_m = to_int_minutes(fval(rec, 'DIRPT'), funit(rec, 'DIRPT'))
        if not (iid and stid and dirpt_m is not None):
            continue
        comp_id, parent_model, _, _ = comp_meta_by_iid.get(iid, (iid, '', 1, None))
        aid = f'corrective:{iid}:{stid}:{idx+1}'
        ad = {
            'id': aid,
            'name': f'修复性维修({iid})',
            'activity_type': 'corrective',
            'aircraft_model': parent_model,
            'equipment_id': comp_id,
            'resource_id': stid,
            'priority': 1,
            'maintenance_methods': ['non_replacement'],
            'replacement_ratio': 0,
            'duration_minutes': dirpt_m,
            'jobs': [],
        }
        p, act_index = add_entity('support_activities', 'activities', aid, ad)
        ad['jobs'] = [make_step(f'REP-{iid}-1', dirpt_m, stid, act_path=p)]
        mark(rec, 'IID', p + '/equipment_id', '关联装用组件 ID')
        mark(rec, 'STID', p + '/resource_id')
        mark(rec, 'DIRPT', p + '/duration_minutes', '直接修理周转换算为分钟')
        attach_dist(rec, 'DIRPD', ad, p)
        repair_act_by_item[iid] = (act_index, dirpt_m)

    # Preventive maintenance activities (MaterielPM + PMLocation) -> preventive activity + aircraft preventive_cycles
    pm_defs = {}
    for _, rec in table_records('MaterielPM'):
        pmid = fval(rec, 'PMID')
        if pmid:
            pm_defs[pmid] = rec

    pm_cycles_by_model = defaultdict(list)
    for idx, (_, rec) in enumerate(table_records('PMLocation')):
        pmid, mid, stid = fval(rec, 'PMID'), fval(rec, 'ID'), fval(rec, 'STID')
        pmt_m = to_int_minutes(fval(rec, 'PMT'), funit(rec, 'PMT'))
        pm_rec = pm_defs.get(pmid)
        if not (pmid and mid and stid and pmt_m is not None and pm_rec):
            continue
        pmint = numeric_value(fval(pm_rec, 'PMINT'))
        opid = fval(pm_rec, 'OPID')
        if pmint is None or pmint <= 0 or not is_flight_hour_clock(opid):
            continue
        aid = f'preventive:{pmid}:{mid}:{stid}:{idx+1}'
        tid = fval(rec, 'TID')
        ad = {
            'id': aid,
            'name': f'预防性维修({pmid})',
            'activity_type': 'preventive',
            'aircraft_model': mid,
            'resource_id': stid,
            'priority': 1,
            'duration_minutes': pmt_m,
            'jobs': [],
        }
        p, _ = add_entity('support_activities', 'activities', aid, ad)
        ad['jobs'] = build_jobs(tid, stid, pmt_m, f'PM-{pmid}-1', p)
        mark(rec, 'PMID', p + '/id')
        mark(rec, 'ID', p + '/aircraft_model')
        mark(rec, 'STID', p + '/resource_id')
        mark(rec, 'PMT', p + '/duration_minutes', '预防维修周转换算为分钟')
        if tid:
            mark(rec, 'TID', p + '/jobs', '关联预防维修作业')
        attach_dist(rec, 'PMTD', ad, p)
        pm_cycles_by_model[mid].append((pmid, aid, float(pmint), pm_rec))

    # 6. Equipment Tree (fused reliability schema)
    parallel_blocks = {}
    for _, rec in table_records('RBDParallel'):
        rbid = fval(rec, 'RBID')
        nbreq = numeric_value(fval(rec, 'NBREQ'))
        if rbid and nbreq is not None and int(nbreq) == nbreq:
            parallel_blocks[rbid] = (int(nbreq), rec)
    k_of_n_by_item = {}
    for _, rec in table_records('RBDParallelStructure'):
        rbid, srbid = fval(rec, 'RBID'), fval(rec, 'SRBID')
        if rbid in parallel_blocks and srbid in items_by_iid:
            k_of_n_by_item[srbid] = (parallel_blocks[rbid][0], parallel_blocks[rbid][1], rec)

    for iid, (gid, parent, n, rec) in comp_meta_by_iid.items():
        item_rec = items_by_iid[iid]
        cd = {
            'id': gid,
            'component_type_id': iid,
            'name': fval(item_rec, 'DESCR') or iid,
            'aircraft_model': parent,
            'quantity': n,
            'redundancy': {'kind': 'series', 'n': n},
        }
        if iid in k_of_n_by_item:
            k, par_rec, _ = k_of_n_by_item[iid]
            if 1 <= k <= n:
                cd['redundancy'] = {'kind': 'k_out_of_n', 'k': k, 'n': n}
        frt = numeric_value(fval(item_rec, 'FRT'))
        opid = fval(item_rec, 'OPID')
        rate_per_hour = None
        if frt is not None and frt >= 0 and is_flight_hour_clock(opid):
            rate_per_hour = float(frt) / 1_000_000.0
        if iid in repair_act_by_item:
            act_idx, rep_min = repair_act_by_item[iid]
            cd['repair_profile'] = {'repair_activity_index': act_idx, 'repair_duration_minutes': rep_min}
        if rate_per_hour is not None:
            cd['instances'] = [{'instance_id': f'{iid}-{i+1}', 'failure_rate_per_hour': rate_per_hour} for i in range(n)]
        p, _ = add_entity('equipment_tree', 'components', gid, cd)
        mark(rec, 'IID', p + '/component_type_id')
        mark(rec, 'MID', p + '/aircraft_model')
        mark(rec, 'QTYPM', p + '/quantity')
        mark(item_rec, 'IID', p + '/component_type_id')
        if fval(item_rec, 'DESCR') is not None:
            mark(item_rec, 'DESCR', p + '/name')
        if rate_per_hour is not None:
            mark(item_rec, 'FRT', p + '/instances', '每百万飞行小时故障率除以1000000')
            mark(item_rec, 'OPID', p + '/instances', '确认为飞行小时基准')
        if iid in k_of_n_by_item and 1 <= k_of_n_by_item[iid][0] <= n:
            mark(k_of_n_by_item[iid][1], 'NBREQ', p + '/redundancy/k', '并联块所需子块数映射为 k_out_of_n.k')

    # 7. Unit, Prelife/PrelifeData, SystemDeployment -> aircraft.assets
    units = {}
    for _, rec in table_records('Unit'):
        unid = fval(rec, 'UNID')
        if unid:
            units[unid] = rec

    prelife_by_plid = {}
    for _, rec in table_records('PrelifeData'):
        plid = fval(rec, 'PLID')
        if plid and is_flight_hour_clock(fval(rec, 'OPID')):
            age = numeric_value(fval(rec, 'AGE'))
            if age is not None:
                prelife_by_plid[plid] = (float(age), rec)

    for dep_idx, (_, rec) in enumerate(table_records('SystemDeployment')):
        sid = fval(rec, 'SID')
        ustid = fval(rec, 'USTID')
        qty = numeric_value(fval(rec, 'QTYPS'))
        plid = fval(rec, 'PLID')
        if not isinstance(sid, str) or not sid or qty is None or qty < 1 or int(qty) != qty or qty > 10000:
            missing_required.append(f'SystemDeployment({sid}): 缺少有效装备数量 QTYPS')
            continue
        station = fval(units[ustid], 'STID') if ustid in units else (ustid if ustid in station_nodes else None)
        for n in range(int(qty)):
            tail = f'{sid}-{dep_idx+1:02d}-{n+1:03d}'
            ad = {'tail_number': tail, 'aircraft_type': sid, 'model': sid, 'initial_state': 'available'}
            if station:
                ad['airport_id'] = station
            if plid and plid in prelife_by_plid:
                fh_age, pl_rec = prelife_by_plid[plid]
                ad['initial_life_state'] = {'flight_hours': fh_age}
            if sid in pm_cycles_by_model:
                ad['preventive_cycles'] = [
                    {
                        'id': pmid,
                        'activity_id': aid,
                        'thresholds': {'flight_hours': fh_int},
                        'initial_life_state': {'flight_hours': 0.0},
                    }
                    for pmid, aid, fh_int, _ in pm_cycles_by_model[sid]
                ]
            p, _ = add_entity('aircraft', 'assets', tail, ad)
            if sid in pm_cycles_by_model:
                for c_idx, (_, _, _, pm_rec) in enumerate(pm_cycles_by_model[sid]):
                    cpath = f'{p}/preventive_cycles/{c_idx}'
                    mark(pm_rec, 'PMID', cpath + '/id')
                    mark(pm_rec, 'MID', p + '/model')
                    mark(pm_rec, 'PMINT', cpath + '/thresholds/flight_hours', '预防维修飞行小时间隔')
                    mark(pm_rec, 'OPID', cpath + '/thresholds/flight_hours', '确认为飞行小时基准')
            synthetic_ids.append({'target': p + '/tail_number', 'value': tail, 'reason': '文档仅提供部署数量，按序生成机尾号'})
            mark(rec, 'SID', p + '/aircraft_type')
            mark(rec, 'SID', p + '/model')
            mark(rec, 'QTYPS', p + '/tail_number', '按部署数量展开机队实例')
            if station:
                mark(rec, 'USTID', p + '/airport_id', '解析 Unit.STID 或直接站点')
                if ustid in units:
                    mark(units[ustid], 'UNID', p + '/airport_id', '关联执行单位')
                    mark(units[ustid], 'STID', p + '/airport_id')
            if plid and plid in prelife_by_plid:
                _, pl_rec = prelife_by_plid[plid]
                mark(rec, 'PLID', p + '/initial_life_state/flight_hours', '关联初始寿命方案')
                mark(pl_rec, 'AGE', p + '/initial_life_state/flight_hours')

    if aircraft['collections']['assets']:
        aircraft['properties']['fleet_count'] = len(aircraft['collections']['assets'])
        aircraft['properties']['initial_ready'] = len(aircraft['collections']['assets'])
        aircraft['properties']['models'] = list(dict.fromkeys(e['definition']['model'] for e in aircraft['collections']['assets']))
    else:
        missing_required.append('SystemDeployment: 未提取到机队规模与部署信息')

    # 8. Horizon (simulation duration)
    if duration_minutes is not None:
        dur_m = int(duration_minutes)
        time_sec['properties'] = {
            'duration_minutes': dur_m,
            'tick_minutes': 1,
            'sample_every_minutes': 60,
            'max_state_frames_single': 2000,
            'requested_steps': dur_m,
        }
        mission_profile['properties']['duration_minutes'] = dur_m
        stop_sec['properties'] = {
            'schema_version': 'stop-policy-v1',
            'mode': 'or',
            'conditions': [{'type': 'duration', 'duration_minutes': dur_m}],
            'defaulted': False,
        }
    else:
        missing_required.append('SimulationHorizon: 225项表未含仿真总时长，生成可执行模型前需指定 --duration-minutes（或从文档说明中确认）')

    # 9. Expand the 5 standard Business IR sections directly (no separate simlox_extensions section).
    # Each remaining SIMLOX table is placed into its natural domain section under
    # /payload/sections/<domain>/collections/<collection> so the Business IR is a single
    # unified 5-domain document covering all 225 fields while keeping existing executable
    # collections 100% compatible with sim_engine_compiler.
    TABLE_SECTION_MAP = {
        'MissionType': ('mission_profile', 'mission_type_extensions'),
        'MissionSystem': ('mission_profile', 'mission_systems'),
        'OperationProfile': ('mission_profile', 'operation_profiles'),
        'Operations': ('mission_profile', 'operations_assignments'),
        'Unit': ('mission_profile', 'units'),
        'System': ('aircraft', 'systems'),
        'SystemDeployment': ('aircraft', 'deployments'),
        'Prelife': ('aircraft', 'prelife_profiles'),
        'PrelifeData': ('aircraft', 'prelife_data'),
        'SystemStructure': ('aircraft', 'system_structures'),
        'SystemFailureRate': ('aircraft', 'system_failure_rates'),
        'Item': ('equipment_tree', 'items'),
        'ItemStructure': ('equipment_tree', 'item_structures'),
        'MaterielPosition': ('equipment_tree', 'materiel_positions'),
        'MaterielStructure': ('equipment_tree', 'materiel_structures'),
        'ItemFailureRate': ('equipment_tree', 'item_failure_rates'),
        'FailureMode': ('equipment_tree', 'failure_modes'),
        'FailureModeFrequency': ('equipment_tree', 'failure_mode_frequencies'),
        'RBDSeries': ('equipment_tree', 'rbd_series'),
        'RBDSeriesStructure': ('equipment_tree', 'rbd_series_structures'),
        'RBDParallel': ('equipment_tree', 'rbd_parallels'),
        'RBDParallelStructure': ('equipment_tree', 'rbd_parallel_structures'),
        'RBDTree': ('equipment_tree', 'rbd_trees'),
        'RBDTreeStructure': ('equipment_tree', 'rbd_tree_structures'),
        'Redundancy': ('equipment_tree', 'redundancies'),
        'RedundancyLink': ('equipment_tree', 'redundancy_links'),
        'Station': ('support_network', 'station_details'),
        'StationStructure': ('support_network', 'station_structures'),
        'StationVariant': ('support_network', 'station_variants'),
        'Resource': ('support_network', 'resources'),
        'ResourceAllocation': ('support_network', 'resource_allocations'),
        'ResourceStationData': ('support_network', 'resource_station_data'),
        'StockAllocation': ('support_network', 'stock_allocations'),
        'MissionPreparation': ('support_activities', 'mission_preparations'),
        'MissionTurnround': ('support_activities', 'mission_turnrounds'),
        'SystemRepair': ('support_activities', 'system_repairs'),
        'ItemRepair': ('support_activities', 'item_repairs'),
        'CMLocation': ('support_activities', 'cm_locations'),
        'MaterielPM': ('support_activities', 'preventive_rules'),
        'PMLocation': ('support_activities', 'pm_locations'),
        'Tasks': ('support_activities', 'tasks'),
        'TaskBreakDown': ('support_activities', 'task_breakdowns'),
        'TaskResource': ('support_activities', 'task_resources'),
        'SubTaskResource': ('support_activities', 'subtask_resources'),
        'TimeDistributions': ('support_activities', 'time_distributions'),
    }

    ext_by_table_entity = defaultdict(list)
    for idx, entry in enumerate(ledger_entries):
        if entry['status'] == 'source_only':
            ext_by_table_entity[(entry['table'], entry['entity'])].append((idx, entry))

    for tbl in sorted({t for (t, _) in ext_by_table_entity.keys()}):
        sec_name, coll_name = TABLE_SECTION_MAP[tbl]
        sections[sec_name]['collections'].setdefault(coll_name, [])
        entities_for_tbl = sorted({ent for (t, ent) in ext_by_table_entity.keys() if t == tbl})
        for ent in entities_for_tbl:
            row_def = {'entity': ent}
            for idx, entry in ext_by_table_entity[(tbl, ent)]:
                fobj = {'value': entry['value']}
                if entry.get('unit'):
                    fobj['unit'] = entry['unit']
                row_def[entry['field']] = fobj
            ep, _ = add_entity(sec_name, coll_name, f'{tbl}:{ent}', row_def)
            for idx, entry in ext_by_table_entity[(tbl, ent)]:
                entry['status'] = 'business_ir_extended'
                entry['reason'] = f'已直接扩充写入标准分区 {sec_name}.{coll_name}（待下游编译器逐步下沉至 Core IR / Plan）'
                entry['targets'].append(f'{ep}/{entry["field"]}')

    extras_list = facts_doc.get('extras', [])
    if extras_list:
        mission_profile['collections'].setdefault('scenario_rules', [])
        for ex_idx, ex in enumerate(extras_list):
            add_entity('mission_profile', 'scenario_rules', f'rule:{ex_idx+1}', {'title': ex.get('title'), 'value': ex.get('value')})

    canonical = {'schema_version': 'aircraft-support-v1-input-v1'}
    for name, sec in sections.items():
        if name == '$root':
            continue
        v = dict(sec['properties'])
        for coll_name, entities in sec['collections'].items():
            v[coll_name] = [e['definition'] for e in entities]
        canonical[name] = v
    business['payload']['source'] = {
        'schema_version': canonical['schema_version'],
        'canonical_sha256': digest(canonical),
    }
    business['fingerprint'] = digest({'version': business['version'], 'payload': business['payload']})

    present_tables = {t for (t, _) in by_table_entity.keys()}
    optional_tables = [
        t['name'] for t in catalog['tables']
        if t['name'] not in present_tables
        and t['name'] not in ('MissionType', 'System', 'SystemDeployment', 'Station')
    ]

    summary = {s: sum(1 for e in ledger_entries if e['status'] == s) for s in ('mapped', 'business_ir_extended', 'source_only', 'unconfirmed', 'explicit_missing', 'superseded')}
    ledger = {
        'format': 'word-facts-business-projection/v1',
        'facts_sha256': digest(facts_doc),
        'summary': summary,
        'coverage': {
            'total_confirmed_facts': summary['mapped'] + summary['business_ir_extended'] + summary['source_only'],
            'in_business_ir_total': summary['mapped'] + summary['business_ir_extended'],
            'executable_core_facts': summary['mapped'],
            'extended_standard_section_facts': summary['business_ir_extended'],
        },
        'readiness': {
            'ready_for_compiler_check': not missing_required and not skipped_unconfirmed,
            'missing_required': missing_required,
            'unconfirmed_count': len(skipped_unconfirmed),
            'optional_tables_not_provided_count': len(optional_tables),
            'optional_note': '未提及的 SIMLOX 可选表（如 RBD、站点变型、替代资源、班次等）不影响基础仿真模型运行。',
        },
        'synthetic_ids': synthetic_ids,
        'notes': notes,
        'extras_preserved': extras_list,
        'fields': ledger_entries,
    }
    return business, ledger


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--facts', type=Path, required=True, help='word-facts.json (simlox-word-facts/v1 or v2)')
    p.add_argument('--business', type=Path, required=True, help='Output Business IR draft JSON')
    p.add_argument('--ledger', type=Path, required=True, help='Output projection ledger & readiness JSON')
    p.add_argument('--inventory', type=Path, help='Source inventory required to validate user confirmations')
    p.add_argument('--contract', choices=('v2', 'legacy-v1'), default='v2', help='Business IR 合同；v2 是完整业务合同，legacy-v1 为旧版编译器投影')
    p.add_argument('--duration-minutes', type=int, default=None, help='Optional simulation horizon in minutes (e.g. 1440 for 1 day)')
    a = p.parse_args()
    try:
        facts_doc = json.loads(a.facts.read_text(encoding='utf-8-sig'))
        catalog = json.loads((Path(__file__).resolve().parent.parent / 'references' / 'simlox-field-catalog.json').read_text(encoding='utf-8'))
        inventory = json.loads(a.inventory.read_text(encoding='utf-8-sig')) if a.inventory else None
        if a.contract == 'v2':
            if a.duration_minutes is not None:
                raise ValueError('--duration-minutes 仅适用于 legacy-v1；v2 不应虚构映射文档之外的仿真时长')
            from word_facts_to_business_v2 import convert
            business, ledger = convert(facts_doc, catalog, inventory)
        else:
            business, ledger = convert_word_facts(facts_doc, catalog, duration_minutes=a.duration_minutes, inventory=inventory)
        for path, obj in ((a.business, business), (a.ledger, ledger)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({
            'business': str(a.business.resolve()),
            'ledger': str(a.ledger.resolve()),
            'summary': ledger['summary'],
            'readiness': ledger['readiness'],
        }, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f'投影失败：{e}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
