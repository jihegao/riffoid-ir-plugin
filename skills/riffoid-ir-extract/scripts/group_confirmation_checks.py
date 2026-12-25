"""Validate user-confirmed column units against source and document scope."""
import re
from semantic_checks import inspect_numeric
from collections import defaultdict

def confirmed_column_units(facts, inventory):
    blocks={(s['id'],b['id']):b for s in inventory.get('sources',[]) for b in s.get('blocks',[])}
    output={}
    for c in facts.get('column_confirmations',[]):
        if c.get('table')!='TimeDistributions' or c.get('field')!='PARAM1':
            raise ValueError('列确认目前仅支持时间分布参数一')
        scope=c.get('scope',{});sid=scope.get('source_id');table=scope.get('table');column=scope.get('column')
        if not isinstance(sid,str) or not isinstance(table,str) or not re.fullmatch(r'/表\d+',table) or not isinstance(column,int) or column<1:
            raise ValueError('列确认需要明确来源、表格和列')
        if c.get('unit')!='小时' or c.get('meaning')!='均值':raise ValueError('列确认的单位或参数意义不受支持')
        evidence=c.get('evidence',[]);user=[]
        for e in evidence:
            b=blocks.get((e.get('source_id'),e.get('block_id')));q=e.get('quote','')
            if not b or b.get('part')!='user-confirmation' or not q or q not in b.get('text',''):
                raise ValueError('列确认需要真实独立的用户确认原文')
            user.append(q)
        if not user or not any(table[1:] in q and ('参数一' in q or '参数1' in q) and '小时' in q and '均值' in q and ('答复' in q or '确认' in q or '同意' in q) for q in user):
            raise ValueError('列确认原文必须包含表格、参数一、均值及小时')
        if any(re.search(r'不确认|未确认|无法确认|不能确认|不等于|不同意',q) for q in user):raise ValueError('列确认含否定表述')
        header=[b for (s,_),b in blocks.items() if s==sid and b.get('location')==f'{table}行1列{column}' and b.get('simple_table') is True]
        if len(header)!=1 or header[0].get('text','').strip() not in ('参数一','参数1'):
            raise ValueError('列确认的来源表头无法匹配参数一')
        pattern=re.compile('^'+re.escape(table)+r'行([2-9]\d*|1\d+)列'+str(column)+'$')
        for i,f in enumerate(facts.get('facts',[])):
            if (f.get('table'),f.get('field'))!=(c['table'],c['field']) or f.get('unit')!=c['unit'] or f.get('uncertain'):continue
            cells=[e for e in f.get('evidence',[]) if e.get('source_id')==sid and pattern.fullmatch(blocks.get((sid,e.get('block_id')),{}).get('location',''))]
            if len(cells)!=1:continue
            raw=dict(f);raw.pop('unit',None);raw['source_value']=cells[0].get('quote','')
            if inspect_numeric(raw,[cells[0].get('quote','')])=='verified':output[i]=evidence
    return output

def selected_conflicts(facts, inventory):
    """Resolve explicit user selections by source; preserve rejected values."""
    blocks={(s['id'],b['id']):b for s in inventory.get('sources',[]) for b in s.get('blocks',[])}
    groups=defaultdict(list)
    for i,f in enumerate(facts.get('facts',[])):
        groups[(f.get('table'),f.get('field'),f.get('entity'))].append((i,f))
    output={}
    for c in facts.get('field_selections',[]):
        key=(c.get('table'),c.get('field'),c.get('entity'));values=groups.get(key,[])
        if len(values)<2:raise ValueError('来源选择需要同一字段的多个事实')
        scope=c.get('scope',{});sid=scope.get('source_id');location=scope.get('location')
        if not isinstance(sid,str) or not isinstance(location,str) or not (re.fullmatch(r'/表\d+',location) or location=='正文段落'):
            raise ValueError('来源选择的文档和位置无效')
        selected=[(i,f) for i,f in values if any(e.get('source_id')==sid and (b:=blocks.get((sid,e.get('block_id')))) and (b.get('location','').startswith(location+'行') if location.startswith('/') else b.get('location')==location) for e in f.get('evidence',[]))]
        if len(selected)!=1:raise ValueError('来源选择未唯一匹配事实')
        evidence=c.get('evidence',[]);quotes=[]
        for e in evidence:
            b=blocks.get((e.get('source_id'),e.get('block_id')));q=e.get('quote','')
            if not b or b.get('part')!='user-confirmation' or not q or q not in b.get('text',''):raise ValueError('来源选择缺少独立用户确认')
            quotes.append(q)
        entity=str(key[2]);short=entity.split(' @ ')[0];short=short[5:] if short.startswith('TASK-') else short
        label=location[1:] if location.startswith('/') else '正文'
        terms={('PMLocation','PMT'):('工时','工作时间','周转'),('Tasks','DESCR'):('说明',),('Tasks','TLID'):('层级',),('Resource','DESCR'):('说明',)}.get(key[:2],())
        if not terms:raise ValueError('来源选择不支持该字段')
        if not any(re.search(r'(?<![A-Za-z0-9])'+re.escape(short)+r'(?![A-Za-z0-9])',q) and any(term in q for term in terms) and ('答复' in q or '确认' in q or '同意' in q) and label in q.split('答复：')[-1] for q in quotes):
            raise ValueError('用户答复未明确对象、字段和采用来源')
        if any(re.search(r'不确认|未确认|无法确认|不能确认|不同意|不采用|不以|不用|不选',q) for q in quotes):raise ValueError('来源选择含否定表述')
        if key in output:raise ValueError('字段存在重复来源选择')
        output[key]={'index':selected[0][0],'evidence':evidence,'location':location}
    return output
