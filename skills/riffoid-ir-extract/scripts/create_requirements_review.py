#!/usr/bin/env python3
"""Build a self-contained, human-readable SIMLOX field review page from agent-extracted facts."""
import argparse
import hashlib
from collections import defaultdict
import html
import json
import os
from pathlib import Path
import re
import sys
import webbrowser
sys.path.insert(0, str(Path(__file__).resolve().parent))
from semantic_checks import equivalent, inspect_numeric, numeric_value
from identity_checks import resolve_identities, resolve_temporary_identities
from group_confirmation_checks import confirmed_column_units, selected_conflicts
from entity_tree import make_tree

DOMAINS = [
    ('mission', '一、任务剖面与执行计划', '描述作战/训练任务类型、适用机型、触发剖面与执行单位'),
    ('equipment', '二、装备结构与初始寿命', '描述整机系统、部署规模、初始寿命方案及成品件装用树'),
    ('reliability', '三、故障参数与冗余模型', '描述系统/物项故障率、故障模式、可靠性框图（RBD）与冗余配置'),
    ('support_net', '四、保障站点、资源与库存', '描述多级保障站点、运输关系、人员/设备台账、班次及备件库存'),
    ('activities', '五、保障活动、维修与分布', '描述飞行前后保障、修复性/预防性维修、作业步骤及概率分布参数'),
]

TABLE_META = {
    'MissionType': ('mission', '任务类型定义'),
    'MissionSystem': ('mission', '任务适用装备'),
    'OperationProfile': ('mission', '任务剖面触发规则'),
    'Operations': ('mission', '单位/站点作战计划'),
    'Unit': ('mission', '执行单位定义'),
    'System': ('equipment', '整机与系统定义'),
    'SystemDeployment': ('equipment', '装备部署配置'),
    'Prelife': ('equipment', '初始寿命方案'),
    'PrelifeData': ('equipment', '初始寿命明细'),
    'Item': ('equipment', '物项（成品件）定义'),
    'ItemStructure': ('equipment', '物项装用关系'),
    'SystemStructure': ('equipment', '系统组成关系'),
    'MaterielPosition': ('equipment', '逻辑安装位置'),
    'MaterielStructure': ('equipment', '物料与位置结构'),
    'ItemFailureRate': ('reliability', '物项故障率'),
    'SystemFailureRate': ('reliability', '系统故障率'),
    'FailureMode': ('reliability', '故障模式定义'),
    'FailureModeFrequency': ('reliability', '故障模式发生频率'),
    'RBDSeries': ('reliability', '串联可靠性框图'),
    'RBDSeriesStructure': ('reliability', '串联框图组成'),
    'RBDParallel': ('reliability', '并联冗余框图'),
    'RBDParallelStructure': ('reliability', '并联框图组成'),
    'RBDTree': ('reliability', '可靠性逻辑树'),
    'RBDTreeStructure': ('reliability', '逻辑树结构'),
    'Redundancy': ('reliability', '传统冗余定义'),
    'RedundancyLink': ('reliability', '冗余链接物项'),
    'Station': ('support_net', '保障站点定义'),
    'StationStructure': ('support_net', '站点层级与运输关系'),
    'StationVariant': ('support_net', '站点变型定义'),
    'Resource': ('support_net', '保障资源定义'),
    'ResourceAllocation': ('support_net', '站点资源配置'),
    'ResourceStationData': ('support_net', '资源故障与班次参数'),
    'TaskResource': ('support_net', '作业级资源需求'),
    'SubTaskResource': ('support_net', '步骤级资源需求'),
    'StockAllocation': ('support_net', '备件库存配置'),
    'MissionPreparation': ('activities', '任务前准备保障'),
    'MissionTurnround': ('activities', '任务后周转保障'),
    'SystemRepair': ('activities', '系统级修复性维修'),
    'ItemRepair': ('activities', '物项级修复性维修'),
    'CMLocation': ('activities', '故障模式纠正维修'),
    'MaterielPM': ('activities', '预防性维修触发规则'),
    'PMLocation': ('activities', '预防性维修站点执行'),
    'Tasks': ('activities', '可复用作业定义'),
    'TaskBreakDown': ('activities', '作业有序步骤分解'),
    'TimeDistributions': ('activities', '仿真时间分布定义'),
}

STATUS_CLASS = {
    '已提取': 'st-ok',
    '暂定关联': 'st-tentative',
    '待确认': 'st-warn',
    '待核对': 'st-danger',
    '明确未提供': 'st-explicit',
    '未提及': 'st-missing',
}


def build(inventory, facts, catalog, ledger=None):
    if inventory.get('format') != 'word-source-inventory/v1' or facts.get('format') not in ('simlox-word-facts/v1', 'simlox-word-facts/v2'):
        raise ValueError('输入清单或事实格式不正确')
    ledger_by_key = defaultdict(list)
    if ledger is not None:
        checksum=hashlib.sha256(json.dumps(facts,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf8')).hexdigest()
        if ledger.get('format')!='word-facts-business-projection/v1' or ledger.get('facts_sha256')!=checksum:
            raise ValueError('Business IR 投影台账与当前事实不匹配，请重新生成')
        for entry in ledger.get('fields',[]):ledger_by_key[(entry.get('table'),entry.get('field'),entry.get('entity'))].append(entry)
    sources = {s['id']: s for s in inventory['sources']}
    if len(sources) != len(inventory['sources']):
        raise ValueError('来源 ID 重复')
    blocks = {(s['id'], b['id']): b for s in sources.values() for b in s['blocks']}
    allowed = {(t['name'], f['name']): f for t in catalog['tables'] for f in t['fields']}
    grouped = defaultdict(list)

    def check_evidence(f, label, missing=False):
        if (not missing and f.get('value') is None) or not isinstance(f.get('evidence'), list) or not f['evidence']:
            raise ValueError(f'{label}: 缺值或缺来源证据')
        quotes = []
        for e in f['evidence']:
            b = blocks.get((e.get('source_id'), e.get('block_id')))
            quote = e.get('quote')
            if not b or not isinstance(quote, str) or not quote.strip() or quote not in b['text']:
                raise ValueError(f'{label}: 引文必须逐字存在于对应来源段落')
            quotes.append(quote)
        return quotes

    for i, f in enumerate(facts.get('facts', [])):
        key = (f.get('table'), f.get('field'))
        if key not in allowed:
            raise ValueError(f'事实 {i+1}: 未知字段 {key}')
        if not isinstance(f.get('entity'), str) or not f['entity'].strip():
            raise ValueError(f'事实 {i+1}: 必须填写适用对象')
        state = f.get('state', 'present')
        if state not in ('present', 'explicit_missing'):
            raise ValueError(f'事实 {i+1}: 未知 state')
        quotes = check_evidence(f, f'事实 {i+1}', missing=state == 'explicit_missing')
        if state == 'explicit_missing':
            if f.get('value') is not None:
                raise ValueError(f'事实 {i+1}: 明确未提供不能同时给值')
            if not any(re.search(r'未提供|未给出|未说明|未知|待定|未确定|缺失|无资料', q) for q in quotes):
                raise ValueError(f'事实 {i+1}: 明确未提供需要相应原文')
            numeric = 'not_applicable'
        else:
            if re.search(r'整数|小数', allowed[key]['metadata']) and numeric_value(f.get('value')) is None:
                raise ValueError(f'事实 {i+1}: 数值字段须提供有限的 JSON 数字；不能用文本冒充数值')
            try:
                numeric = inspect_numeric(f, quotes)
            except ValueError as e:
                raise ValueError(f'事实 {i+1}: {e}') from e
        item = dict(f)
        item['_raw_index'] = i
        item['_numeric_check'] = numeric
        grouped[key].append(item)

    items = [item for values in grouped.values() for item in values]
    chosen_conflicts = selected_conflicts(facts, inventory)
    confirmed_columns = confirmed_column_units(facts, inventory)
    for idx, ev in confirmed_columns.items():
        # grouped preserves insertion order per field, not globally.
        raw=facts['facts'][idx]
        matches=[i for i in items if (i['table'],i['field'],i['entity'],i.get('value'))==(raw['table'],raw['field'],raw['entity'],raw.get('value'))]
        if len(matches)==1:
            matches[0]['_numeric_check']='verified'
            matches[0]['_semantic_confirmation']=ev
    resolve_identities(items, blocks, allowed)
    if facts['format'] == 'simlox-word-facts/v2':
        def validate_confirmation(c, words):
            if not isinstance(c.get('evidence'), list) or not c['evidence']:
                raise ValueError('用户确认缺少证据')
            quotes = []
            for e in c['evidence']:
                b = blocks.get((e.get('source_id'), e.get('block_id')))
                q = e.get('quote')
                if not b or b.get('part') != 'user-confirmation' or not isinstance(q, str) or not q.strip() or q not in b['text']:
                    raise ValueError('用户确认必须引用独立用户确认来源的原文')
                quotes.append(q)
            if any(re.search(r'不确认|未确认|无法确认|不是|不等于|错误|存疑|不应|不同意|否认|不确定|不能确认', q) for q in quotes):
                raise ValueError('用户答复包含否定或不确定表述，不能当作确认')
            if not any(re.search(r'确认|同意|确定', q) for q in quotes) or not all(any(str(w) in q for q in quotes) for w in words):
                raise ValueError('用户确认原文必须明确确认并包含对象和值')

        identity_confirmations = facts.get('identity_confirmations', [])
        for c in identity_confirmations:
            if not all(isinstance(c.get(k), str) and c[k].strip() for k in ('table', 'field', 'name', 'formal_id')):
                raise ValueError('用户确认的对象或正式标识缺失')
            validate_confirmation(c, [c['name'], c['formal_id']])
        resolve_temporary_identities(items, identity_confirmations)

        required = {'固定': 1, '固定分布': 1, '指数': 1, '指数分布': 1, '正态': 2, '正态分布': 2,
                    '威布尔': 2, '威布尔分布': 2, '对数正态': 2, '对数正态分布': 2}
        for item in items:
            if item['field'] not in {'DURND', 'IQTYD', 'DIRPD', 'SURPD', 'CMTD', 'PMTD', 'RMDTD'} or item.get('state', 'present') != 'present':
                continue
            definitions = [d for d in items if (d['table'], d['field']) == ('TimeDistributions', 'DISTID') and d.get('value') == item.get('value')]
            if len({d['entity'] for d in definitions}) != 1:
                item['_distribution_incomplete'] = True
                continue
            entity = definitions[0]['entity']
            part_items = [d for d in items if d['table'] == 'TimeDistributions' and d['entity'] == entity and d.get('state', 'present') == 'present']
            parts = {d['field']: d for d in part_items}
            if any(any(not equivalent(values[0], v) for v in values[1:]) for values in ([d for d in part_items if d['field'] == field] for field in parts)):
                item['_distribution_incomplete'] = True
                continue
            family = parts.get('BASED', {}).get('value')
            need = required.get(family)
            if need is None or any('PARAM' + str(n) not in parts for n in range(1, need + 1)):
                item['_distribution_incomplete'] = True

        for c in facts.get('field_confirmations', []):
            if not all(isinstance(c.get(k), str) and c[k].strip() for k in ('table', 'field', 'entity')) or 'value' not in c:
                raise ValueError('字段确认缺少对象、字段或数值')
            validate_confirmation(c, [c['entity'], str(c['value'])])
            field_def = allowed.get((c['table'], c['field']))
            if not field_def or not any(c['field'] in e['quote'] or field_def['meaning'] in e['quote'] for e in c['evidence']):
                raise ValueError('字段确认原文必须指明字段或字段含义')
            matched = [i for i in items if (i['table'], i['field'], i['entity']) == (c['table'], c['field'], c['entity']) and i.get('state', 'present') == 'present']
            if len(matched) != 1 or matched[0].get('value') != c['value']:
                raise ValueError('字段确认与唯一事实的数值不一致')
            matched[0]['uncertain'] = False
            if matched[0].get('_numeric_check') == 'derived_unconfirmed':
                matched[0]['_numeric_check'] = 'verified'
            matched[0]['_semantic_confirmation'] = c['evidence']

    for i, item in enumerate(facts.get('extras', [])):
        if not isinstance(item.get('title'), str) or not item['title'].strip():
            raise ValueError(f'补充需求 {i+1}: 缺少标题')
        check_evidence(item, f'补充需求 {i+1}')

    # Field availability is meaningful per identified object in the same
    # SIMLOX table (whose grain defines the entity), not across unrelated tables.
    # Optional entity declarations let the agent register an object before it
    # has extracted any of that object's fields.
    entities_by_table = defaultdict(dict)
    for item in items:
        entities_by_table[item['table']].setdefault(item['entity'], None)
    table_names = {t['name'] for t in catalog['tables']}
    declarations = facts.get('entities', [])
    if not isinstance(declarations, list):
        raise ValueError('对象清单 entities 必须为数组')
    for i, declaration in enumerate(declarations):
        if not isinstance(declaration, dict) or declaration.get('table') not in table_names:
            raise ValueError(f'对象 {i+1}: 未知表')
        entity = declaration.get('entity')
        if not isinstance(entity, str) or not entity.strip():
            raise ValueError(f'对象 {i+1}: 必须填写对象名称')
        check_evidence({'value': entity, 'evidence': declaration.get('evidence')}, f'对象 {i+1}')
        entities_by_table[declaration['table']].setdefault(entity, None)
    known_entity_count = sum(len(entities) for entities in entities_by_table.values())
    unknown_tables = sum(1 for t in catalog['tables'] if not entities_by_table[t['name']])
    unknown_table_rows = sum(len(t['fields']) for t in catalog['tables'] if not entities_by_table[t['name']])

    counts = defaultdict(int)
    domain_sections = defaultdict(list)
    domain_stats = defaultdict(lambda: defaultdict(int))
    domain_nav = defaultdict(list)
    attention_items = []
    esc = lambda x: html.escape(str(x), quote=True)

    for t in catalog['tables']:
        dom_id, cn_title = TABLE_META.get(t['name'], ('other', t['name']))
        rows = []
        tbl_counts = defaultdict(int)
        for field in t['fields']:
            values = grouped.get((t['name'], field['name']), [])
            by_entity = defaultdict(list)
            for f in values:
                by_entity[f['entity']].append(f)
            # Iterate all entities known anywhere in this table, even when the
            # current field has no fact for one of them. If the whole table has
            # no known entity, show a clearly labelled table-level placeholder.
            table_entities = list(entities_by_table[t['name']]) or ['']
            for entity in table_entities:
                by_entity.setdefault(entity, [])
            for entity, entity_facts in by_entity.items():
                present = [f for f in entity_facts if f.get('state', 'present') == 'present']
                missing = [f for f in entity_facts if f.get('state') == 'explicit_missing']
                selection = chosen_conflicts.get((t['name'],field['name'],entity))
                selected_present = [f for f in present if not selection or f['_raw_index']==selection['index']]
                conflict = (bool(present and missing) or any(not equivalent(present[0], f) for f in present[1:])) and not selection
                uncertain = any(f.get('uncertain') or f.get('_identity_unverified') or f.get('_distribution_incomplete') or f['_numeric_check'] in ('unverified', 'derived_unconfirmed') or (not f.get('_semantic_confirmation') and any(w in str(f.get('note') or '') for w in ('候选', '待确认', '需确认', '未经确认'))) for f in selected_present)
                tentative = any(f.get('_identity_temporary') for f in selected_present)
                status = '待核对' if conflict else '待确认' if uncertain else '暂定关联' if tentative else '已提取' if present else '明确未提供' if missing else '未提及'
                counts[status] += 1
                tbl_counts[status] += 1
                domain_stats[dom_id][status] += 1

                value_blocks = []
                source_blocks = []
                row_notes = []
                for f in entity_facts:
                    text = '明确未提供' if f.get('state') == 'explicit_missing' else (f['value'] if isinstance(f['value'], str) else json.dumps(f['value'], ensure_ascii=False))
                    unit = f' {esc(f["unit"])}' if f.get('unit') else ''
                    val_cls = 'val-missing' if f.get('state') == 'explicit_missing' else 'val-main'
                    value_blocks.append(f'<div class="{val_cls}">{esc(text)}{unit}</div>')

                    notes = []
                    if selection:
                        notes.append('用户已选择此来源；其他值保留备查。' if f['_raw_index']==selection['index'] else '未采用该来源值，保留备查。')
                    if f.get('note') and not f.get('_semantic_confirmation'):
                        notes.append(f['note'])
                    if f.get('_identity_temporary'):
                        notes.append('同类型同名称匹配唯一声明，使用临时标识；不是已确认的正式标识，仍需业务确认。')
                    if f.get('_identity_unverified'):
                        notes.append('分布引用未能唯一匹配已声明的分布定义。' if f['field'] in {'DURND', 'IQTYD', 'DIRPD', 'SURPD', 'CMTD', 'PMTD', 'RMDTD'} else '来源名称与正式标识是否相同需确认。')
                    if f.get('_identity_ambiguous'):
                        notes.append('该值同时匹配多个标识空间，不能自动确定引用对象。')
                    if f.get('_distribution_incomplete'):
                        notes.append('分布类型或该类型所需参数不完整、未知或存在歧义；请用户提供定义和单位。')
                    if f['_numeric_check'] == 'derived_unconfirmed':
                        notes.append('由原文周期容差自动换算的候选比例（公式核验通过）；请确认换算口径。')
                    if f['_numeric_check'] == 'unverified':
                        notes.append('数值或单位未完成机械核对；需确认来源与换算。')
                    if f.get('_identity_direct'):
                        notes.append('标识声明：已关联同表表头与数据列；仍需核对业务含义和作用范围。' if f.get('_header_evidence') else '正式标识：来源中有标识声明；仍需核对业务含义和作用范围。')
                    row_notes.extend(notes)

                    ev = []
                    for e in f['evidence']:
                        src, block = sources[e['source_id']], blocks[(e['source_id'], e['block_id'])]
                        loc = block.get('location', '') or '正文'
                        where = f"《{src['name']}》· {loc} · 第{block['paragraph']}段"
                        ev.append(f'<li><span class="ev-loc">{esc(where)}</span><blockquote>{esc(e["quote"])}</blockquote></li>')
                    if selection and f['_raw_index']==selection['index']:
                        for e in selection['evidence']:
                            ev.append(f'<li class="ev-confirm"><span class="ev-loc">《{esc(sources[e["source_id"]]["name"])}》· 用户选择</span><blockquote>{esc(e["quote"])}</blockquote></li>')
                    if f.get('_semantic_confirmation'):
                        for e in f['_semantic_confirmation']:
                            ev.append(f'<li class="ev-confirm"><span class="ev-loc">《{esc(sources[e["source_id"]]["name"])}》· 用户确认</span><blockquote>{esc(e["quote"])}</blockquote></li>')

                    refs = []
                    if f.get('_identity_temporary_id'):
                        label = f"临时对象标识：{f['_identity_temporary_id']}；候选类型：{f['_identity_candidate_namespace']}"
                        if f.get('_identity_formal_id'):
                            label += f"；用户确认正式标识：{f['_identity_formal_id']}"
                        candidate = []
                        for e in f['_identity_candidate_evidence'] + f.get('_identity_confirmation_evidence', []):
                            src, block = sources[e['source_id']], blocks[(e['source_id'], e['block_id'])]
                            candidate.append(f'<li>《{esc(src["name"])}》· {esc(block.get("location", ""))}<blockquote>{esc(e["quote"])}</blockquote></li>')
                        refs.append(f'<details class="ref-box"><summary>{esc(label)}</summary><ul>{"".join(candidate)}</ul></details>')
                    if f.get('_identity_reference'):
                        decl = []
                        for e in f['_identity_reference_evidence']:
                            src, block = sources[e['source_id']], blocks[(e['source_id'], e['block_id'])]
                            decl.append(f'<li>《{esc(src["name"])}》· {esc(block.get("location", ""))}<blockquote>{esc(e["quote"])}</blockquote></li>')
                        refs.append(f'<details class="ref-box"><summary>标识关联依据：{esc(f["_identity_reference"])}</summary><ul>{"".join(decl)}</ul></details>')

                    note_html = ''.join(f'<p class="note{" note-subtle" if n.startswith("正式标识：") else ""}">{esc(n)}</p>' for n in notes)
                    source_blocks.append(f'<div class="fact">{note_html}<ul class="ev-list">{"".join(ev)}</ul>{"".join(refs)}</div>')

                if conflict:
                    source_blocks.insert(0, '<p class="note">同一对象存在不同值或缺失状态，需核对。</p>')
                if status in ('待核对', '待确认', '暂定关联') or (status == '未提及' and entity):
                    summary_val = ' / '.join(str(f.get('value', '明确未提供')) for f in entity_facts)
                    first_reason = ('该对象此字段尚未抽取；需核对原文是否提供' if status == '未提及' else
                                    '同一对象存在不同值或缺失状态' if conflict else (row_notes[0] if row_notes else '需人工确认'))
                    attention_items.append((t['name'], cn_title, field['meaning'], field['name'], entity, status, summary_val, first_reason))

                val_html = ''.join(value_blocks) if value_blocks else '<span class="muted">—</span>'
                src_html = ''.join(source_blocks) if source_blocks else ('<span class="muted">该对象此字段尚未抽取，请核对原文是否提供</span>' if entity else '<span class="muted">本表尚未识别对象，请核对原文</span>')
                entity_html = f'<span class="entity-pill">{esc(entity)}</span>' if entity else '<span class="muted">尚未识别对象</span>'
                badge_cls = STATUS_CLASS.get(status, 'st-missing')
                shown_status = '未提及/未抽取' if status == '未提及' else status
                ir_html = ''
                if ledger is not None:
                    ir_states={e.get('status') for e in ledger_by_key.get((t['name'],field['name'],entity),[])}
                    if 'mapped' in ir_states:ir_label='Business IR：正式业务字段已写入' if ledger.get('business_contract')=='aircraft-business-ir/v2' else 'Business IR：核心字段已写入'
                    elif 'business_ir_extended' in ir_states:ir_label='Business IR：扩展资料已保存'
                    elif 'unconfirmed' in ir_states:ir_label='Business IR：待确认，未写入'
                    elif 'source_only' in ir_states:ir_label='Business IR：仅保留来源'
                    else:ir_label='Business IR：无可写入值'
                    ir_html=f'<div class="field-meta">{esc(ir_label)}</div>'
                search = esc(' '.join([cn_title, t['name'], field['name'], field['meaning'], entity, status, shown_status] + [str(f.get('value', '')) for f in entity_facts]))
                rows.append(
                    f'<tr data-status="{esc(status)}" data-domain="{esc(dom_id)}" data-entity="{esc(entity)}" data-search="{search}">'
                    f'<td><div class="field-cn">{esc(field["meaning"])}</div>'
                    f'<div class="field-meta"><code class="code-tag">{esc(field["name"])}</code><span>{esc(field["metadata"])}</span></div></td>'
                    f'<td>{entity_html}</td>'
                    f'<td>{val_html}</td>'
                    f'<td><span class="badge {badge_cls}">{shown_status}</span>{ir_html}</td>'
                    f'<td class="src-col">{src_html}</td></tr>'
                )

        tbl_extracted = tbl_counts['已提取']
        tbl_todo = tbl_counts['待核对'] + tbl_counts['待确认'] + tbl_counts['暂定关联'] + tbl_counts['明确未提供'] + tbl_counts['未提及']
        tbl_total = sum(tbl_counts.values())
        sec_id = f'tbl-{t["name"]}'
        domain_nav[dom_id].append(f'<a href="#{esc(sec_id)}">{esc(cn_title)} <small>{tbl_extracted}/{tbl_total}</small></a>')
        todo_pill = f'<span class="pill-warn">待处理 {tbl_todo}</span>' if tbl_todo else ''
        domain_sections[dom_id].append(
            f'<section id="{esc(sec_id)}" class="table-card" data-domain="{esc(dom_id)}">'
            f'<div class="sec-head"><div><h3>{esc(cn_title)} <code class="code-tag">{esc(t["name"])}</code></h3>'
            f'<p class="sec-desc">{esc(t["grain"])} · {esc(t["relationship"])}</p></div>'
            f'<div class="sec-pills"><span class="pill-ok">已提取 {tbl_extracted}</span>{todo_pill}</div></div>'
            f'<div class="table-wrap"><table><thead><tr>'
            f'<th class="col-field">业务字段</th><th class="col-entity">适用对象</th><th class="col-val">提取内容</th>'
            f'<th class="col-status">状态</th><th class="col-src">来源原文与核验依据</th>'
            f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div></section>'
        )

    grouped_html = []
    nav_html = []
    tab_html = ['<button type="button" class="tab active" data-domain="">全部业务域</button>']
    for dom_id, dom_title, dom_desc in DOMAINS:
        if not domain_sections[dom_id]:
            continue
        ok_n = domain_stats[dom_id]['已提取']
        todo_n = sum(domain_stats[dom_id][st] for st in ('待核对', '待确认', '暂定关联', '明确未提供', '未提及'))
        short_name = dom_title.split('、', 1)[-1]
        tab_html.append(f'<button type="button" class="tab" data-domain="{esc(dom_id)}">{esc(short_name)} ({ok_n})</button>')
        nav_html.append(f'<details open><summary>{esc(dom_title)}</summary><div class="nav-links">{"".join(domain_nav[dom_id])}</div></details>')
        grouped_html.append(
            f'<div class="domain-group" data-domain="{esc(dom_id)}">'
            f'<div class="domain-banner"><h2>{esc(dom_title)}</h2><p>{esc(dom_desc)}（本域已提取 {ok_n} 项，待处理 {todo_n} 项）</p></div>'
            f'{"".join(domain_sections[dom_id])}</div>'
        )

    extra_rows = []
    for f in facts.get('extras', []):
        evidence = ''.join(
            f'<li><span class="ev-loc">《{esc(sources[e["source_id"]]["name"])}》· {esc(blocks[(e["source_id"], e["block_id"])]["location"])}</span><blockquote>{esc(e["quote"])}</blockquote></li>'
            for e in f['evidence']
        )
        value = f['value'] if isinstance(f['value'], str) else json.dumps(f['value'], ensure_ascii=False)
        extra_rows.append(f'<article class="extra-card"><h4>{esc(f["title"])}</h4><p class="val-main">{esc(value)}</p><ul class="ev-list">{evidence}</ul></article>')
    extra_section = ''
    if extra_rows:
        tab_html.append(f'<button type="button" class="tab" data-domain="extras">补充需求 ({len(extra_rows)})</button>')
        nav_html.append('<div class="nav-extra"><a href="#sec-extras">补充需求（未对应字段）</a></div>')
        extra_section = (
            f'<div class="domain-group" data-domain="extras">'
            f'<section id="sec-extras" class="table-card" data-domain="extras">'
            f'<div class="sec-head"><div><h2>补充需求（未对应字段）</h2>'
            f'<p class="sec-desc">文档中重要但不在 SIMLOX 45 表 225 字段内的业务规则与指标定义</p></div></div>'
            f'<div class="extra-grid">{"".join(extra_rows)}</div></section></div>'
        )

    attention_html = ''
    if attention_items:
        att_rows = ''.join(
            f'<tr><td><a href="#tbl-{esc(tname)}">{esc(cnt)}</a> · {esc(fm)} <code>{esc(fn)}</code></td>'
            f'<td><span class="entity-pill">{esc(ent)}</span></td>'
            f'<td><span class="badge {STATUS_CLASS.get(st, "st-warn")}">{esc("未提及/未抽取" if st == "未提及" else st)}</span></td>'
            f'<td>{esc(sv)}</td><td class="note">{esc(rsn)}</td></tr>'
            for tname, cnt, fm, fn, ent, st, sv, rsn in attention_items
        )
        attention_html = (
            f'<section class="attention-box"><h3>重点待处理事项（共 {len(attention_items)} 项）</h3>'
            f'<p class="sec-desc">以下条目存在冲突、缺定义、口径待确认、临时关联或对象字段尚未抽取；尚未抽取不代表原文肯定未提供。点击表名可跳转。</p>'
            f'<div class="table-wrap"><table><thead><tr><th>位置与字段</th><th>对象</th><th>状态</th><th>当前值</th><th>原因说明</th></tr></thead>'
            f'<tbody>{att_rows}</tbody></table></div></section>'
        )

    warnings = ''.join(f'<li>《{esc(s["name"])}》：{esc(w)}</li>' for s in sources.values() for w in s.get('warnings', []))
    warnings_html = f'<section class="warn-box"><h3>需人工检查的文档提示</h3><ul>{warnings}</ul></section>' if warnings else ''
    source_chips = ''.join(f'<span class="doc-chip">{esc(s["name"])}</span>' for s in sources.values())
    total_todo = sum(counts[st] for st in ('待核对', '待确认', '暂定关联', '明确未提供', '未提及'))
    entity_tree = make_tree(items, chosen_conflicts)

    content = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>仿真建模需求核对文档</title><style>
:root{--bg:#f4f7fb;--card:#ffffff;--ink:#0f172a;--muted:#64748b;--line:#e2e8f0;--brand:#1e3a5f;--brand2:#2563eb;
--ok-bg:#dcfce7;--ok-fg:#166534;--tent-bg:#fef3c7;--tent-fg:#92400e;--warn-bg:#ffedd5;--warn-fg:#9a3412;
--danger-bg:#fee2e2;--danger-fg:#991b1b;--exp-bg:#ede9fe;--exp-fg:#5b21b6;--miss-bg:#f1f5f9;--miss-fg:#475569;
font-family:system-ui,-apple-system,"Microsoft YaHei","PingFang SC",sans-serif;color:var(--ink);background:var(--bg)}
*{box-sizing:border-box}body{margin:0;line-height:1.55}
header{background:linear-gradient(135deg,#0f2942 0%,#1d4e89 100%);color:#fff;padding:1.75rem 2rem}
.header-inner{max-width:1440px;margin:0 auto;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:1rem}
header h1{margin:0 0 .35rem;font-size:1.65rem;letter-spacing:.02em}
header .sub{opacity:.88;font-size:.92rem}
.doc-list{display:flex;flex-wrap:wrap;gap:.45rem;margin-top:.75rem}
.doc-chip{background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.28);border-radius:999px;padding:.2rem .75rem;font-size:.82rem}
.layout{max-width:1440px;margin:0 auto;padding:1.25rem;display:grid;grid-template-columns:250px minmax(0,1fr);gap:1.25rem;align-items:start}
aside.sidebar{position:sticky;top:1rem;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:1rem;max-height:calc(100vh - 2rem);overflow:auto}
aside h3{margin:0 0 .75rem;font-size:.95rem;color:var(--brand)}
.tree-indent{margin-left:.65rem;padding-left:.55rem;border-left:1px solid #dbe3ee}.tree-select{border:0;background:transparent;text-align:left;color:#1e3a5f;font:inherit;cursor:pointer;padding:.25rem;overflow-wrap:anywhere}.tree-select:hover,.tree-select.selected{background:#dbeafe;border-radius:5px}.tree-leaf{margin:.15rem 0}.tree-warning{color:#9a3412;font-size:.8rem}.view-button{background:#1d4ed8;color:white;border:0;border-radius:7px;padding:.55rem .85rem;cursor:pointer}.object-card{background:white;border:1px solid var(--line);border-radius:12px;padding:1rem;margin-bottom:1rem}.object-card h2{margin:.2rem 0}.object-card .table-wrap{margin-top:1rem}.tree-tip{font-size:.8rem;color:var(--muted)}
aside details{margin-bottom:.55rem}aside summary{cursor:pointer;font-weight:600;font-size:.86rem;color:#1e293b;padding:.25rem 0}
.nav-links{display:flex;flex-direction:column;gap:.2rem;padding:.2rem 0 .2rem .65rem;border-left:2px solid #e2e8f0;margin-top:.2rem}
.nav-links a,.nav-extra a{text-decoration:none;color:#334155;font-size:.82rem;padding:.22rem .4rem;border-radius:6px;display:flex;justify-content:space-between;gap:.4rem}
.nav-links a:hover,.nav-extra a:hover{background:#eff6ff;color:var(--brand2)}
.nav-links small{color:var(--muted)}
.nav-extra{margin-top:.6rem;padding-top:.6rem;border-top:1px solid var(--line);font-weight:600}
main{min-width:0}
.kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:.75rem;margin-bottom:1rem}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:.85rem 1rem;cursor:pointer;transition:transform .12s,box-shadow .12s;text-align:left}
.kpi:hover{transform:translateY(-2px);box-shadow:0 4px 12px rgba(15,23,42,.07)}
.kpi.active{outline:2px solid var(--brand2)}
.kpi-num{font-size:1.55rem;font-weight:700;line-height:1.2}
.kpi-label{font-size:.8rem;color:var(--muted);margin-top:.2rem}
.kpi-ok .kpi-num{color:var(--ok-fg)}.kpi-warn .kpi-num{color:var(--warn-fg)}.kpi-danger .kpi-num{color:var(--danger-fg)}.kpi-miss .kpi-num{color:var(--miss-fg)}
.toolbar{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:1rem;margin-bottom:1rem;position:sticky;top:.5rem;z-index:10;box-shadow:0 4px 14px rgba(15,23,42,.05)}
.tabs{display:flex;flex-wrap:wrap;gap:.45rem;margin-bottom:.75rem}
.tab{border:1px solid #cbd5e1;background:#f8fafc;color:#334155;border-radius:999px;padding:.35rem .85rem;font-size:.84rem;cursor:pointer;font-weight:500}
.tab:hover{background:#eff6ff;border-color:#93c5fd}
.tab.active{background:var(--brand);color:#fff;border-color:var(--brand)}
.controls{display:flex;flex-wrap:wrap;gap:.75rem;align-items:center}
.controls input[type=search]{flex:1 1 240px;padding:.5rem .75rem;border:1px solid #cbd5e1;border-radius:8px;font:inherit}
.controls select{padding:.5rem .65rem;border:1px solid #cbd5e1;border-radius:8px;font:inherit;background:#fff}
.toggle{display:inline-flex;align-items:center;gap:.35rem;font-size:.85rem;color:#334155;cursor:pointer;user-select:none}
.notice{font-size:.82rem;color:var(--muted);margin:.6rem 0 0}
.domain-banner{margin:1.5rem 0 .75rem;padding:.85rem 1.1rem;background:linear-gradient(90deg,#e8f0fe 0%,#f8fafc 100%);border-left:4px solid var(--brand);border-radius:0 10px 10px 0}
.domain-banner h2{margin:0;font-size:1.15rem;color:var(--brand)}
.domain-banner p{margin:.2rem 0 0;font-size:.85rem;color:#475569}
.table-card,.attention-box,.warn-box{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:1rem 1.15rem;margin-bottom:1rem}
.attention-box{border-left:4px solid #ea580c;background:#fffaf5}
.warn-box{border-left:4px solid #d97706;background:#fffbeb}
.sec-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-start;gap:.75rem;margin-bottom:.75rem}
.sec-head h3,.sec-head h2{margin:0;font-size:1.05rem;color:#0f172a}
.sec-desc{margin:.25rem 0 0;font-size:.84rem;color:var(--muted)}
.sec-pills{display:flex;gap:.4rem;flex-wrap:wrap}
.pill-ok{background:var(--ok-bg);color:var(--ok-fg);border-radius:999px;padding:.15rem .6rem;font-size:.78rem;font-weight:600}
.pill-warn{background:var(--warn-bg);color:var(--warn-fg);border-radius:999px;padding:.15rem .6rem;font-size:.78rem;font-weight:600}
.table-wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;min-width:720px}
th,td{padding:.65rem .7rem;text-align:left;border-bottom:1px solid #edf2f7;vertical-align:top;overflow-wrap:anywhere}
th{background:#f8fafc;font-size:.82rem;color:#475569;font-weight:600;border-bottom:1px solid var(--line)}
tbody tr:hover{background:#fafcff}
.col-field{width:20%}.col-entity{width:15%}.col-val{width:17%}.col-status{width:10%}.col-src{width:38%}
.field-cn{font-weight:600;color:#0f172a;font-size:.92rem}
.field-meta{margin-top:.2rem;display:flex;flex-wrap:wrap;gap:.35rem;align-items:center;font-size:.76rem;color:var(--muted)}
.code-tag{background:#f1f5f9;color:#334155;border:1px solid #e2e8f0;border-radius:5px;padding:.05rem .35rem;font-family:ui-monospace,Consolas,monospace;font-size:.76rem}
.entity-pill{display:inline-block;background:#eff6ff;color:#1d4ed8;border:1px solid #dbeafe;border-radius:6px;padding:.12rem .45rem;font-size:.8rem;font-weight:500}
.val-main{font-size:.96rem;font-weight:600;color:#0f172a}
.val-missing{font-size:.88rem;color:var(--exp-fg);font-weight:600}
.badge{display:inline-block;border-radius:999px;padding:.18rem .6rem;font-size:.78rem;font-weight:600;white-space:nowrap}
.st-ok{background:var(--ok-bg);color:var(--ok-fg)}.st-tentative{background:var(--tent-bg);color:var(--tent-fg)}
.st-warn{background:var(--warn-bg);color:var(--warn-fg)}.st-danger{background:var(--danger-bg);color:var(--danger-fg)}
.st-explicit{background:var(--exp-bg);color:var(--exp-fg)}.st-missing{background:var(--miss-bg);color:var(--miss-fg)}
.note{margin:0 0 .35rem;font-size:.82rem;color:#9a3412}
.note-subtle{color:#64748b}
.ev-list{list-style:none;padding:0;margin:0}
.ev-list li{margin-bottom:.35rem}
.ev-loc{display:block;font-size:.76rem;color:var(--muted)}
blockquote{margin:.2rem 0 0;padding:.25rem .6rem;border-left:3px solid #cbd5e1;background:#f8fafc;border-radius:0 6px 6px 0;color:#334155;font-size:.84rem}
.ev-confirm blockquote{border-left-color:#16a34a;background:#f0fdf4}
.ref-box{margin-top:.35rem;font-size:.8rem;color:#334155}
.ref-box summary{cursor:pointer;color:var(--brand2);font-weight:500}
.ref-box ul{margin:.3rem 0 0;padding-left:1rem}
.extra-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:.85rem}
.extra-card{border:1px solid var(--line);border-radius:10px;padding:.9rem;background:#fafcff}
.extra-card h4{margin:0 0 .35rem;color:var(--brand)}
.muted{color:#94a3b8;font-size:.84rem}
body.compact .note-subtle,body.compact .ev-loc{display:none}
body.compact blockquote{background:transparent;padding:.1rem .45rem;font-size:.8rem}
@media (max-width:980px){.layout{grid-template-columns:1fr}aside.sidebar{position:static;max-height:none}.toolbar{position:static}}
@media print{aside.sidebar,.toolbar{display:none}.layout{display:block}body{background:#fff}.table-card{break-inside:avoid}}
</style></head><body>
<header><div class="header-inner">
  <div>
    <h1>仿真建模需求核对文档</h1>
    <div class="sub">按五大业务域整理的 Word 需求抽取结果 · 共 __TABLES__ 张表、__FIELDS__ 个 SIMLOX 字段</div>
    <div class="doc-list">__SOURCES__</div>
  </div>
</div></header>
<div class="layout">
  <aside class="sidebar"><h3>按对象浏览</h3><p class="tree-tip">依据文档明确的对象关系整理；无法确定的关系单独列出。</p>__ENTITY_TREE__<details><summary>按 SIMLOX 数据表浏览</summary>__NAV__</details></aside>
  <main>
    <section id="object-view" class="object-card"><h2 id="object-title">选择左侧对象查看需求</h2><p class="sec-desc">展开飞机、基地或任务，选择对象查看字段、来源和 Business IR 状态。装用件和库存备件分别展示；不确定的归属请在待确认目录核对。</p><div id="object-fields"></div><button type="button" class="view-button" id="open-field-review">按字段核对全部对象</button></section>
    <div id="field-review" hidden>
    <div class="kpi-grid">
      <button type="button" class="kpi active" data-kstatus=""><div class="kpi-num">__TOTAL_ROWS__</div><div class="kpi-label">字段核对行（含未识别表占位）</div></button>
      <button type="button" class="kpi kpi-ok" data-kstatus="已提取"><div class="kpi-num">__FOUND__</div><div class="kpi-label">已提取（通过核验）</div></button>
      <button type="button" class="kpi kpi-warn" data-kstatus="待确认"><div class="kpi-num">__UNCERTAIN__</div><div class="kpi-label">待确认</div></button>
      <button type="button" class="kpi kpi-warn" data-kstatus="暂定关联"><div class="kpi-num">__TENTATIVE__</div><div class="kpi-label">暂定关联</div></button>
      <button type="button" class="kpi kpi-danger" data-kstatus="待核对"><div class="kpi-num">__CONFLICT__</div><div class="kpi-label">待核对（存在冲突）</div></button>
      <button type="button" class="kpi kpi-miss" data-kstatus="未提及"><div class="kpi-num">__MISSING__</div><div class="kpi-label">未提及/未抽取（含表占位）</div></button>
      <button type="button" class="kpi kpi-miss" data-kstatus="明确未提供"><div class="kpi-num">__EXPLICIT__</div><div class="kpi-label">原文明确未提供</div></button>
    </div>
    __WARNINGS__
    __ATTENTION__
    <div class="toolbar">
      <div class="tabs">__TABS__</div>
      <div class="controls">
        <input id="q" type="search" placeholder="搜索中文名、英文表/字段、对象名或原文内容...">
        <select id="s" aria-label="按状态筛选"><option value="">全部状态</option><option>已提取</option><option>暂定关联</option><option>待核对</option><option>待确认</option><option>明确未提供</option><option value="未提及">未提及/未抽取</option></select>
        <select id="entityFilter" aria-label="按已识别对象精确筛选"><option value="">全部已识别对象及表占位</option></select>
        <label class="toggle"><input id="hideMissing" type="checkbox"> 隐藏未提及/未抽取</label>
        <label class="toggle"><input id="compactMode" type="checkbox" checked> 简洁阅读模式</label>
      </div>
      <p class="notice">按每张表已识别出的对象逐字段检查；同一名称跨表分别统计，共 __KNOWN_ENTITIES__ 个表内对象。__UNKNOWN_TABLES__ 张表尚未识别对象，其 __UNKNOWN_ROWS__ 行为表级占位。未提及/未抽取表示需要核对原文，不能断言原文没有；部分字段可能是可选或不适用，不能要求一律填写。未识别的对象不会自动出现。已提取是形式核验状态，并非用户确认或已验证模型。</p>
      <p class="notice">整理概况：已提取 __FOUND__，暂定关联 __TENTATIVE__，待核对 __CONFLICT__，待确认 __UNCERTAIN__，明确未提供 __EXPLICIT__，未提及/未抽取 __MISSING__（待处理及表占位 __TODO__）。字段写入 Business IR 不表示下游编译或运行支持。</p>
    </div>
    __TABLE_CONTENT__
    </div>
  </main>
</div>
<script>
const q=document.querySelector('#q'),s=document.querySelector('#s'),hm=document.querySelector('#hideMissing'),cm=document.querySelector('#compactMode'),ef=document.querySelector('#entityFilter');
const entityNames=[...new Set([...document.querySelectorAll('.domain-group tr[data-entity]')].map(r=>r.dataset.entity).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'zh-CN'));
entityNames.forEach(name=>{const opt=document.createElement('option');opt.value=name;opt.textContent=name;ef.appendChild(opt);});
let activeDomain='';
const objectView=document.querySelector('#object-view'),fieldReview=document.querySelector('#field-review'),objectFields=document.querySelector('#object-fields');
document.querySelector('#open-field-review').addEventListener('click',()=>{fieldReview.hidden=false;fieldReview.scrollIntoView({behavior:'smooth'});});
document.querySelectorAll('.nav-links a,.nav-extra a').forEach(a=>a.addEventListener('click',()=>{fieldReview.hidden=false;}));
document.querySelectorAll('.tree-select').forEach(btn=>btn.addEventListener('click',event=>{
  event.stopPropagation();
  document.querySelectorAll('.tree-select').forEach(b=>b.classList.toggle('selected',b===btn));
  const entities=JSON.parse(btn.dataset.entities);
  document.querySelector('#object-title').textContent=btn.textContent;
  objectFields.replaceChildren();
  document.querySelectorAll('#field-review section.table-card').forEach(section=>{
    const rows=[...section.querySelectorAll('tbody tr[data-entity]')].filter(r=>entities.includes(r.dataset.entity));
    if(!rows.length)return;
    const group=document.createElement('section');
    const heading=document.createElement('h3');heading.textContent=section.querySelector('h3')?.textContent||'相关字段';group.appendChild(heading);
    const wrap=document.createElement('div');wrap.className='table-wrap';
    const table=document.createElement('table');table.appendChild(section.querySelector('thead').cloneNode(true));
    const body=document.createElement('tbody');rows.forEach(row=>{const copy=row.cloneNode(true);copy.hidden=false;body.appendChild(copy);});table.appendChild(body);wrap.appendChild(table);group.appendChild(wrap);objectFields.appendChild(group);
  });
  objectView.scrollIntoView({behavior:'smooth',block:'start'});
}));
function applyCompact(){document.body.classList.toggle('compact',cm.checked);}
function filter(){
  const v=q.value.trim().toLowerCase(), st=s.value, hideM=hm.checked;
  document.querySelectorAll('.domain-group').forEach(g=>{
    const domMatch=!activeDomain||g.dataset.domain===activeDomain;
    if(!domMatch){g.hidden=true;return;}
    let groupHasVisible=false;
    g.querySelectorAll('section.table-card').forEach(sec=>{
      const rows=Array.from(sec.querySelectorAll('tbody tr'));
      if(!rows.length){sec.hidden=false;groupHasVisible=true;return;}
      let anyRow=false;
      rows.forEach(r=>{
        const ok=(!v||r.dataset.search.toLowerCase().includes(v))&&(!st||r.dataset.status===st)&&(!ef.value||r.dataset.entity===ef.value)&&(!hideM||r.dataset.status!=='未提及');
        r.hidden=!ok;
        if(ok)anyRow=true;
      });
      sec.hidden=!anyRow;
      if(anyRow)groupHasVisible=true;
    });
    g.hidden=!groupHasVisible;
  });
  document.querySelectorAll('.kpi').forEach(k=>k.classList.toggle('active',k.dataset.kstatus===st));
}
document.querySelectorAll('.tab').forEach(btn=>btn.addEventListener('click',()=>{
  activeDomain=btn.dataset.domain;
  document.querySelectorAll('.tab').forEach(b=>b.classList.toggle('active',b===btn));
  filter();
}));
document.querySelectorAll('.kpi').forEach(btn=>btn.addEventListener('click',()=>{
  s.value=btn.dataset.kstatus;
  filter();
}));
q.addEventListener('input',filter);s.addEventListener('change',filter);hm.addEventListener('change',filter);cm.addEventListener('change',applyCompact);ef.addEventListener('change',filter);
applyCompact();filter();
</script></body></html>'''

    replacements = {
        '__TABLES__': len(catalog['tables']),
        '__FIELDS__': len(allowed),
        '__TOTAL_ROWS__': sum(counts.values()),
        '__KNOWN_ENTITIES__': known_entity_count,
        '__UNKNOWN_TABLES__': unknown_tables,
        '__UNKNOWN_ROWS__': unknown_table_rows,
        '__FOUND__': counts['已提取'],
        '__TENTATIVE__': counts['暂定关联'],
        '__CONFLICT__': counts['待核对'],
        '__UNCERTAIN__': counts['待确认'],
        '__EXPLICIT__': counts['明确未提供'],
        '__MISSING__': counts['未提及'],
        '__TODO__': total_todo,
        '__SOURCES__': source_chips,
        '__NAV__': ''.join(nav_html),
        '__ENTITY_TREE__': entity_tree,
        '__TABS__': ''.join(tab_html),
        '__WARNINGS__': warnings_html,
        '__ATTENTION__': attention_html,
        '__TABLE_CONTENT__': ''.join(grouped_html) + extra_section,
    }
    content = re.sub('|'.join(re.escape(key) for key in replacements), lambda m: str(replacements[m.group()]), content)
    return content, dict(counts)


def request_open(path):
    """Ask the OS to open a local file. This cannot verify browser display."""
    target = path.resolve(strict=True)
    if os.name == 'nt':
        os.startfile(str(target))
        return True
    return bool(webbrowser.open(target.as_uri()))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inventory', type=Path, required=True)
    p.add_argument('--facts', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--ledger', type=Path, help='匹配当前事实的 Business IR 投影台账，可显示各字段写入情况')
    p.add_argument('--open', action='store_true', help='生成后尝试打开本机浏览器')
    a = p.parse_args()
    try:
        if a.output.resolve() in (a.inventory.resolve(), a.facts.resolve()):
            raise ValueError('输出不能覆盖输入')
        inventory = json.loads(a.inventory.read_text(encoding='utf-8-sig'))
        facts = json.loads(a.facts.read_text(encoding='utf-8-sig'))
        catalog = json.loads((Path(__file__).resolve().parent.parent / 'references' / 'simlox-field-catalog.json').read_text(encoding='utf-8'))
        ledger = json.loads(a.ledger.read_text(encoding='utf-8-sig')) if a.ledger else None
        page, counts = build(inventory, facts, catalog, ledger=ledger)
        a.output.parent.mkdir(parents=True, exist_ok=True)
        a.output.write_text(page, encoding='utf-8')
        opening = 'not_requested'
        if a.open:
            try:
                opening = 'launch_requested' if request_open(a.output) else 'launch_failed'
            except (OSError, ValueError) as e:
                opening = 'launch_failed'
                print(f'系统打开请求失败：{e}', file=sys.stderr)
            print('网页已生成；打开请求已提交，页面是否可见需要在浏览器中确认。' if opening == 'launch_requested' else '无法自动打开，请在文件管理器中打开生成的 HTML。', file=sys.stderr)
        print(json.dumps({'page': str(a.output.resolve()), 'counts': counts, 'open_status': opening}, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f'生成失败：{e}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
