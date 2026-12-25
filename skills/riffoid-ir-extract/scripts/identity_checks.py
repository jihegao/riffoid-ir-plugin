"""Conservative source identifier declarations and namespace-aware references."""
from collections import defaultdict
import hashlib
import re

IDENTITY_FIELDS={'SID','IID','RID','STID','MSTID','USTID','PRID','SPRID','SRBID','TID','PLID','MID','ID','MTID','FMID','PMID','RLID','RBID','UNID','MPID',
 'MSID','MMID','MRBID','STVID','ARID','DIRPTID','SURPTID','POINT','SHPID','GSID','BSID','CBSID','GIID','TCID','TLID','SUTID','DISTID','OPMID','PLIND',
 'DURND','IQTYD','DIRPD','SURPD','CMTD','PMTD','RMDTD'}
DEFINITIONS={('MissionType','MTID'),('System','SID'),('Item','IID'),('Unit','UNID'),('Station','STID'),
 ('Resource','RID'),('OperationProfile','PRID'),('Prelife','PLID'),('FailureMode','FMID'),('MaterielPM','PMID'),
 ('Tasks','TID'),('RBDSeries','RBID'),('RBDParallel','RBID'),('RBDTree','RBID'),('Redundancy','RLID'),
 ('MaterielPosition','MPID'),('StationVariant','STVID'),('TimeDistributions','DISTID')}
SYSTEM={('System','SID')}; ITEM={('Item','IID')}; STATION={('Station','STID')}; UNIT={('Unit','UNID')}
RESOURCE={('Resource','RID')}; TASK={('Tasks','TID')}; MISSION={('MissionType','MTID')}; PROFILE={('OperationProfile','PRID')}
BLOCK={('RBDSeries','RBID'),('RBDParallel','RBID'),('RBDTree','RBID')}
MATERIAL=SYSTEM|ITEM|{('MaterielPosition','MPID')}
TARGETS={
 'SID':SYSTEM,'MSID':SYSTEM,'IID':ITEM,'RID':RESOURCE,'ARID':RESOURCE,
 'STID':STATION,'MSTID':STATION,'USTID':UNIT|STATION,'UNID':UNIT,
 'MTID':MISSION,'PRID':PROFILE,'SPRID':PROFILE|MISSION,
 'TID':TASK,'DIRPTID':TASK,'SURPTID':TASK,'PLID':{('Prelife','PLID')},
 'MID':MATERIAL,'MMID':MATERIAL,'ID':MATERIAL,'SRBID':MATERIAL|BLOCK,'MRBID':BLOCK,
 'FMID':{('FailureMode','FMID')},'PMID':{('MaterielPM','PMID')},
 'RLID':{('Redundancy','RLID')},'MPID':{('MaterielPosition','MPID')},
 'BSID':SYSTEM,'CBSID':SYSTEM,'DISTID':{('TimeDistributions','DISTID')},
 'STVID':{('StationVariant','STVID')},
 'DURND':{('TimeDistributions','DISTID')},'IQTYD':{('TimeDistributions','DISTID')},
 'DIRPD':{('TimeDistributions','DISTID')},'SURPD':{('TimeDistributions','DISTID')},
 'CMTD':{('TimeDistributions','DISTID')},'PMTD':{('TimeDistributions','DISTID')},'RMDTD':{('TimeDistributions','DISTID')},
}
TABLE_TARGETS={('RBDSeriesStructure','RBID'):{('RBDSeries','RBID')},
               ('RBDParallelStructure','RBID'):{('RBDParallel','RBID')},
               ('RBDTreeStructure','RBID'):{('RBDTree','RBID')}}
MARKER=re.compile(r'编号|标识|代码|代号|编码|\bID\b',re.I)
CELL=re.compile(r'^(.*?/表\d+行\d+)列(\d+)$')
COLUMN_CELL=re.compile(r'^(.*?/表\d+)行(\d+)列(\d+)$')
# The supplied mapping defines DISTID as the distribution name, not merely a
# formal identifier; an exact same-row name label is sufficient for this field.
NAME_DECLARATIONS={('TimeDistributions','DISTID')}
HEADER_ALIASES={
 ('System','GSID'):{'系统组','系统组标识','系统组编号'},
 ('Item','GIID'):{'物项组','物项组编号','物项组标识'},
 ('Tasks','TCID'):{'类别','类别代码','作业类别代码'},
 ('Tasks','TLID'):{'层级','层级代码','作业层级代码'},
 ('TimeDistributions','DISTID'):{'分布名称','分布标识'},
}


def direct_identifier(item, blocks, allowed):
    quotes=[e['quote'] for e in item['evidence']]
    span=item.get('identifier_evidence')
    value=str(item['value'])
    if isinstance(span,str) and any(span in q for q in quotes) and value in span and MARKER.search(span):
        return True
    # A short unambiguous source phrase can itself assert an identifier,
    # even if the agent omitted the optional identifier_evidence property.
    for q in quotes:
        if re.search(r'(?:标识|编号|代码|代号|编码)\s*(?:为|是|：|:|=)\s*'+re.escape(value)+r'(?![\w-])',q):
            return True
    # A table may have label and value in different cells. Both must be cited,
    # in one physical row of one document part, and the label must match the
    # catalog's field meaning. A column header in a different row is not enough.
    expected=allowed[(item['table'],item['field'])]['meaning']
    for a in item['evidence']:
        label=a['quote'].strip();ba=blocks[(a['source_id'],a['block_id'])]
        ca=CELL.match(ba.get('location',''))
        if not ca or label!=expected or not (MARKER.search(label) or (item['table'],item['field']) in NAME_DECLARATIONS):continue
        for b in item['evidence']:
            bb=blocks[(b['source_id'],b['block_id'])];cb=CELL.match(bb.get('location',''))
            if (cb and a['source_id']==b['source_id'] and ba['part']==bb['part'] and ca.group(1)==cb.group(1)
                    and ca.group(2)!=cb.group(2) and b['quote'].strip()==value):return True
    # Column headers describe values in later rows only when the inventory
    # establishes an unmerged table and a unique first-row matching header.
    # Restrict this inference to declarations, not arbitrary ID references.
    key=(item['table'], item['field'])
    if key not in DEFINITIONS and key not in HEADER_ALIASES:return False
    aliases=HEADER_ALIASES.get(key,{expected})
    for e in item['evidence']:
        b=blocks[(e['source_id'],e['block_id'])];cell=COLUMN_CELL.fullmatch(b.get('location',''))
        if not cell or b.get('simple_table') is not True or int(cell.group(2))<=1 or e['quote'].strip()!=value:continue
        table,_,col=cell.groups()
        headers=[h for (sid,_),h in blocks.items() if sid==e['source_id'] and h.get('part')==b.get('part')
                 and h.get('simple_table') is True and (m:=COLUMN_CELL.fullmatch(h.get('location','')))
                 and m.group(1)==table and m.group(2)=='1' and h.get('text','').strip() in aliases]
        if len(headers)==1 and COLUMN_CELL.fullmatch(headers[0]['location']).group(3)==col:
            item['_header_evidence']={'source_id':e['source_id'],'block_id':headers[0]['id'],'quote':headers[0]['text']}
            item['evidence'] = list(item['evidence']) + [item['_header_evidence']]
            return True
    return False


def resolve_identities(items, blocks, allowed):
    registry=defaultdict(list)
    for item in items:
        if item.get('state','present')!='present' or item['field'] not in IDENTITY_FIELDS:continue
        item['_identity_direct']=direct_identifier(item,blocks,allowed)
        key=(item['table'],item['field'])
        if key in DEFINITIONS and item['_identity_direct']:
            registry[(key,str(item['value']))].append(item)
    ambiguous=set()
    for marker,decls in registry.items():
        # A profile ID can intentionally have many trigger rows; other distinct
        # declared entities with the same identifier cannot be chosen safely.
        if marker[0] != ('OperationProfile','PRID') and len({d['entity'] for d in decls})>1:
            ambiguous.add(marker)
            for declaration in decls:
                declaration['_identity_unverified']=True
                declaration['_identity_ambiguous']=True
    for item in items:
        if item.get('state','present')!='present' or item['field'] not in IDENTITY_FIELDS:continue
        if item['_identity_direct']:continue
        key=(item['table'],item['field'])
        targets=TABLE_TARGETS.get(key,TARGETS.get(item['field'],set()))
        found={target for target in targets if registry.get((target,str(item['value'])))}
        if len(found)==1 and (next(iter(found)),str(item['value'])) not in ambiguous:
            target=next(iter(found))
            item['_identity_reference']=f'{target[0]}.{target[1]}'
            item['_identity_reference_evidence']=[e for declaration in registry[(target,str(item['value']))] for e in declaration['evidence']]
        else:
            item['_identity_unverified']=True
            if len(found)>1 or any((target,str(item['value'])) in ambiguous for target in found):item['_identity_ambiguous']=True


def resolve_temporary_identities(items, confirmations):
    """Link a uniquely declared name within its definition namespace.

    This is a tentative candidate, never proof that the source name is an ID.
    Definition objects with different entity scopes are not combined. A
    validated user confirmation can bind a formal ID to that unique candidate.
    """
    registry=defaultdict(list)
    for item in items:
        key=(item['table'],item['field'])
        if item.get('state','present')!='present' or key not in DEFINITIONS: continue
        name=item.get('value')
        if not isinstance(name,str) or not name.strip(): continue
        if not any(name in e['quote'] for e in item['evidence']): continue
        registry[(key,name)].append(item)
    unique={k:v for k,v in registry.items() if len({d['entity'] for d in v})==1}
    formal={}
    seen_ids={}
    for c in confirmations:
        key=((c['table'],c['field']),c['name'])
        if key not in unique: raise ValueError('用户确认的对象未唯一声明，不能绑定正式标识')
        value=c['formal_id']; ns=key[0]
        if any(d.get('_identity_direct') and d['value']!=value for d in unique[key]):raise ValueError('用户确认与原文正式标识冲突，需要人工核对')
        if key in formal and formal[key]['formal_id']!=value: raise ValueError('同一对象有多个不同的用户确认标识')
        if (ns,value) in seen_ids and seen_ids[(ns,value)]!=key: raise ValueError('不同对象不能共用同一正式标识')
        formal[key]=c;seen_ids[(ns,value)]=key
    for item in items:
        if item.get('state','present')!='present' or not item.get('_identity_unverified'): continue
        if item.get('_identity_ambiguous'):continue
        key=(item['table'],item['field']);name=item.get('value')
        if not isinstance(name,str):continue
        if key in DEFINITIONS: candidates=[(key,name)] if (key,name) in unique else []
        else:
            targets=TABLE_TARGETS.get(key,TARGETS.get(item['field'],set()))
            candidates=[(target,name) for target in targets if (target,name) in unique]
        if len(candidates)!=1:continue
        obj=candidates[0];definitions=unique[obj]
        # A second declaration matching another namespace remains ambiguous.
        item['_identity_unverified']=False
        item['_identity_candidate_namespace']='.'.join(obj[0])
        item['_identity_candidate_evidence']=[e for d in definitions for e in d['evidence']]
        digest=hashlib.sha256(('\x00'.join((*obj[0],obj[1],definitions[0]['entity']))).encode('utf-8')).hexdigest()[:16]
        item['_identity_temporary_id']='tmp-'+digest
        if obj in formal:
            item['_identity_formal_id']=formal[obj]['formal_id']
            item['_identity_confirmation_evidence']=formal[obj]['evidence']
            item['_identity_user_confirmed']=True
        else:item['_identity_temporary']=True
