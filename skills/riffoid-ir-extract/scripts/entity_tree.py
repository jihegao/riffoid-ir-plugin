"""Build a conservative navigation tree from validated SIMLOX facts."""
from collections import defaultdict
import html
import json


def make_tree(items, selections):
    groups = defaultdict(list)
    for f in items:
        groups[(f['table'], f['entity'], f['field'])].append(f)

    def value(table, entity, field):
        fs = groups.get((table, entity, field), [])
        selection = selections.get((table, field, entity))
        if selection:
            fs = [f for f in fs if f['_raw_index'] == selection['index']]
        if not fs or any(f.get('state', 'present') != 'present' or f.get('uncertain') or f.get('_identity_unverified') or f.get('_identity_temporary') for f in fs):
            return None
        vals = {str(f.get('value')) for f in fs}
        return next(iter(vals)) if len(vals) == 1 else None

    def records(table):
        return list(dict.fromkeys(e for t, e, _ in groups if t == table))

    def registry(table, id_field):
        result = defaultdict(list)
        for entity in records(table):
            ident = value(table, entity, id_field)
            if ident:
                result[ident].append(entity)
        return {k: v[0] for k, v in result.items() if len(v) == 1}

    systems = registry('System', 'SID')
    parts = registry('Item', 'IID')
    stations = registry('Station', 'STID')
    resources = registry('Resource', 'RID')
    missions = registry('MissionType', 'MTID')
    children = defaultdict(list)
    unresolved = []
    linked_systems = set()
    for entity in records('SystemStructure'):
        child = value('SystemStructure', entity, 'SID')
        parent = value('SystemStructure', entity, 'MSID')
        if child in systems and parent in systems and child != parent:
            children[parent].append(('system', child, entity))
            linked_systems.add(child)
        else:
            unresolved.append(('系统关系待确认', entity))
    for entity in records('ItemStructure'):
        child = value('ItemStructure', entity, 'IID')
        parent = value('ItemStructure', entity, 'MID')
        if child in parts and ((parent in systems) != (parent in parts)) and child != parent:
            children[parent].append(('item', child, entity))
        else:
            unresolved.append(('装用关系待确认', entity))

    esc = lambda x: html.escape(str(x), quote=True)
    def label(table, entity, ident):
        descr = value(table, entity, 'DESCR')
        return f'{descr}（{ident}）' if descr and descr != ident else ident

    def button(title, entities):
        data = esc(json.dumps(list(dict.fromkeys(entities)), ensure_ascii=False))
        return f'<button type="button" class="tree-select" data-entities="{data}">{esc(title)}</button>'

    def item_node(ident, relation, seen):
        if ident in seen:
            return '<div class="tree-warning">装用关系存在循环，请核对</div>'
        qty = value('ItemStructure', relation, 'QTYPM')
        suffix = f' · 每父项 {qty} 件' if qty is not None else ''
        title = button(label('Item', parts[ident], ident) + suffix, [parts[ident], relation])
        branches = [item_node(child, rel, seen | {ident}) for kind, child, rel in children.get(ident, []) if kind == 'item']
        return f'<details><summary>{title}</summary><div class="tree-indent">{"".join(branches)}</div></details>' if branches else f'<div class="tree-leaf">{title}</div>'

    def system_node(ident, relation=None, seen=frozenset()):
        if ident in seen:
            return '<div class="tree-warning">系统关系存在循环，请核对</div>'
        entity = systems[ident]
        rel = ([relation] if relation else []) + [r for r in records('SystemDeployment') if value('SystemDeployment', r, 'SID') == ident]
        branches = []
        for kind, child, rel_entity in children.get(ident, []):
            if kind == 'system':
                branches.append(system_node(child, rel_entity, seen | {ident}))
            else:
                branches.append(item_node(child, rel_entity, seen | {ident}))
        title = button(label('System', entity, ident), [entity] + rel)
        return f'<details open><summary>{title}</summary><div class="tree-indent">{"".join(branches)}</div></details>'

    aircraft = ''.join(system_node(i) for i in systems if i not in linked_systems)
    base_nodes = []
    for ident, entity in stations.items():
        linked = []
        for rel in records('ResourceAllocation'):
            rid = value('ResourceAllocation', rel, 'RID')
            if value('ResourceAllocation', rel, 'STID') == ident and rid in resources:
                qty = value('ResourceAllocation', rel, 'RQTY')
                linked.append('<div class="tree-leaf">' + button('资源：' + label('Resource', resources[rid], rid) + (f' · {qty}' if qty is not None else ''), [resources[rid], rel]) + '</div>')
        for rel in records('StockAllocation'):
            iid = value('StockAllocation', rel, 'IID')
            if value('StockAllocation', rel, 'STID') == ident and iid in parts:
                qty = value('StockAllocation', rel, 'ISTOH')
                linked.append('<div class="tree-leaf">' + button('库存备件：' + label('Item', parts[iid], iid) + (f' · 在手 {qty}' if qty is not None else ''), [parts[iid], rel]) + '</div>')
        base_nodes.append(f'<details><summary>{button(label("Station", entity, ident), [entity])}</summary><div class="tree-indent">{"".join(linked)}</div></details>')
    mission_nodes = ''.join('<div class="tree-leaf">' + button(label('MissionType', e, i), [e] + [r for r in records('MissionSystem') if value('MissionSystem', r, 'MTID') == i]) + '</div>' for i, e in missions.items())
    unknown = ''.join('<div class="tree-leaf">' + button(title + '：' + entity, [entity]) + '</div>' for title, entity in unresolved)
    return (f'<details open><summary>飞机与装备</summary><div class="tree-indent">{aircraft or "尚无可识别对象"}</div></details>'
            f'<details open><summary>基地</summary><div class="tree-indent">{"".join(base_nodes) or "尚无可识别对象"}</div></details>'
            f'<details open><summary>任务</summary><div class="tree-indent">{mission_nodes or "尚无可识别对象"}</div></details>'
            f'<details><summary>待确认归属（{len(unresolved)}）</summary><div class="tree-indent">{unknown or "暂无"}</div></details>')
