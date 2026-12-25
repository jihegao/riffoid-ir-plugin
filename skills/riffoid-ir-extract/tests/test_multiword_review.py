import importlib.util
import json
from pathlib import Path
from html.parser import HTMLParser
import tempfile
import unittest
from docx import Document

ROOT = Path(__file__).resolve().parents[1]
def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT/'scripts'/f'{name}.py')
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod
reader = load('read_word_sources')
pagegen = load('create_requirements_review')
CATALOG = json.loads((ROOT/'references'/'simlox-field-catalog.json').read_text(encoding='utf-8'))


class MultiWordTests(unittest.TestCase):
    def test_each_identified_object_has_its_table_fields_including_missing(self):
        texts=['任务标识 M1','M1时长2小时','任务标识 M2','还有任务 M3','M2时长3小时']
        blocks=[{'id':str(i),'text':t,'part':'document','paragraph':i+1,'location':'正文'} for i,t in enumerate(texts)]
        inventory={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'需求','warnings':[],'blocks':blocks}]}
        def ev(i):return [{'source_id':'d','block_id':str(i),'quote':texts[i]}]
        facts={'format':'simlox-word-facts/v2','facts':[
            {'table':'MissionType','field':'MTID','entity':'M1','value':'M1','identifier_evidence':texts[0],'evidence':ev(0)},
            {'table':'MissionType','field':'DURN','entity':'M1','value':2,'unit':'小时','source_value':'2小时','evidence':ev(1)},
            {'table':'MissionType','field':'MTID','entity':'M2','value':'M2','identifier_evidence':texts[2],'evidence':ev(2)}],
            'entities':[{'table':'MissionType','entity':'M3','evidence':ev(3)}]}
        class Rows(HTMLParser):
            def __init__(self):super().__init__();self.table=None;self.row=None;self.in_code=False;self.results={}
            def handle_starttag(self,tag,attrs):
                a=dict(attrs)
                if tag=='section' and a.get('id','').startswith('tbl-'):self.table=a['id'][4:]
                elif tag=='tr' and self.table and 'data-status' in a:self.row={'status':a['data-status'],'entity':a.get('data-entity'),'field':''}
                elif self.row is not None and tag=='code':self.in_code=True
            def handle_data(self,text):
                if self.row is not None and self.in_code:self.row['field']+=text
            def handle_endtag(self,tag):
                if tag=='code':self.in_code=False
                elif tag=='tr' and self.row is not None:
                    self.results[(self.table,self.row['entity'],self.row['field'])]=self.row['status'];self.row=None
                elif tag=='section' and self.table:self.table=None
        page,counts=pagegen.build(inventory,facts,CATALOG)
        rows=Rows();rows.feed(page)
        self.assertEqual(rows.results[('MissionType','M1','DURN')],'已提取')
        self.assertEqual(rows.results[('MissionType','M2','DURN')],'未提及')
        self.assertEqual(rows.results[('MissionType','M3','MTID')],'未提及')
        self.assertEqual(rows.results[('MissionType','M3','DURN')],'未提及')
        self.assertEqual(rows.results[('Item','','IID')],'未提及')
        self.assertNotIn(('Item','M1','IID'),rows.results)
        self.assertEqual(sum(k[0]=='MissionType' for k in rows.results),30)
        self.assertEqual(sum(counts.values()),245)
        self.assertIn('该对象此字段尚未抽取，请核对原文是否提供',page)
        self.assertIn('本表尚未识别对象',page)
        self.assertIn('id="entityFilter"',page)
        facts['facts'].append({'table':'MissionType','field':'DURN','entity':'M2','value':3,'unit':'小时','source_value':'3小时','evidence':ev(4)})
        updated,after=pagegen.build(inventory,facts,CATALOG)
        rows=Rows();rows.feed(updated)
        self.assertEqual(rows.results[('MissionType','M2','DURN')],'已提取')
        self.assertEqual(after['未提及'],counts['未提及']-1)
        facts['entities'][0]['evidence']=[]
        with self.assertRaisesRegex(ValueError,'缺值或缺来源证据'):pagegen.build(inventory,facts,CATALOG)

    def test_five_real_docx_to_review_with_source_conflicts_and_missing(self):
        texts = ['任务编号 M1', 'M1任务时长120分钟', 'M1任务时长150分钟', '基地库存雷达2件', '其他需求：保密']
        with tempfile.TemporaryDirectory() as temp:
            docs = []
            for i, text in enumerate(texts):
                d = Document(); d.add_heading(f'文档{i+1}', level=1)
                if i == 3:
                    table = d.add_table(rows=1, cols=2); table.cell(0, 0).text = '库存'; table.cell(0, 1).text = text
                else: d.add_paragraph(text)
                path = Path(temp)/f'{i+1}.docx'; d.save(path)
                docs.append(reader.read_document(path, f'doc-{i+1}'))
            inventory = {'format': 'word-source-inventory/v1', 'sources': docs}
            def evidence(index):
                block = next(b for b in docs[index]['blocks'] if texts[index] in b['text'])
                return {'source_id': docs[index]['id'], 'block_id': block['id'], 'quote': texts[index]}
            facts = {'format': 'simlox-word-facts/v1', 'facts': [
                {'table': 'MissionType', 'field': 'MTID', 'entity': 'M1', 'value': 'M1', 'identifier_evidence':'编号 M1', 'evidence': [evidence(0)]},
                {'table': 'MissionType', 'field': 'DURN', 'entity': 'M1', 'value': 120, 'unit': '分钟', 'source_value':'120分钟', 'evidence': [evidence(1)]},
                {'table': 'MissionType', 'field': 'DURN', 'entity': 'M1', 'value': 150, 'unit': '分钟', 'source_value':'150分钟', 'evidence': [evidence(2)]},
                {'table': 'StockAllocation', 'field': 'ISTOH', 'entity': 'BASE/RADAR', 'value': 2, 'source_value':'2件', 'evidence': [evidence(3)]}],
                'extras': [{'title': '保密要求', 'value': '保密', 'evidence': [evidence(4)]}]}
            page, counts = pagegen.build(inventory, facts, CATALOG)
            self.assertEqual(len(docs), 5)
            self.assertEqual(sum(counts.values()), 225)
            self.assertEqual(counts['待核对'], 1)
            self.assertEqual(counts['已提取'], 2)
            self.assertEqual(counts['未提及'], 222)
            self.assertIn('M1任务时长120分钟', page); self.assertIn('M1任务时长150分钟', page)
            self.assertIn('表1行1列2', page); self.assertIn('补充需求（未对应字段）', page)
            self.assertIn('其他需求：保密', page)

    def test_evidence_must_be_real_and_html_is_escaped(self):
        inventory = {'format': 'word-source-inventory/v1', 'sources': [{'id': 'd', 'name': '<img src=x>', 'warnings': [],
            'blocks': [{'id': 'b', 'text': '<script>alert(1)</script>', 'part': 'document', 'paragraph': 1, 'location': '段落'}]}]}
        facts = {'format': 'simlox-word-facts/v1', 'facts': [{'table': 'MissionType', 'field': 'DESCR', 'entity': 'X',
            'value': '<script>alert(1)</script>', 'evidence': [{'source_id': 'd', 'block_id': 'b', 'quote': '<script>alert(1)</script>'}]}]}
        page, _ = pagegen.build(inventory, facts, CATALOG)
        self.assertNotIn('<script>alert(1)</script>', page)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', page)
        self.assertNotIn('<img src=x>', page)
        facts['facts'][0]['evidence'][0]['quote'] = 'not present'
        with self.assertRaisesRegex(ValueError, '引文'):
            pagegen.build(inventory, facts, CATALOG)

    def test_unknown_field_rejected_and_legacy_doc_not_faked(self):
        with self.assertRaisesRegex(ValueError, 'docx'):
            reader.read_document('legacy.doc', 'doc-1')
        with self.assertRaisesRegex(ValueError, '未知字段'):
            pagegen.build({'format': 'word-source-inventory/v1', 'sources': []},
                {'format': 'simlox-word-facts/v1', 'facts': [{'table': 'X', 'field': 'Y'}]}, CATALOG)

    def test_wrong_numeric_claim_rejected_for_arabic_and_chinese(self):
        for quote,span in [('任务时间2.5小时','2.5小时'),('任务时间两点五小时','两点五小时')]:
            inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'a','warnings':[],
                'blocks':[{'id':'b','text':quote,'part':'document','paragraph':1,'location':'正文'}]}]}
            f={'format':'simlox-word-facts/v1','facts':[{'table':'MissionType','field':'DURN','entity':'M',
                'value':999,'unit':'小时','source_value':span,'evidence':[{'source_id':'d','block_id':'b','quote':quote}]}]}
            with self.assertRaisesRegex(ValueError,'不一致'): pagegen.build(inv,f,CATALOG)
            f['facts'][0].pop('source_value')
            with self.assertRaisesRegex(ValueError,'数值'): pagegen.build(inv,f,CATALOG)
            f['facts'][0]['value']='999'
            with self.assertRaisesRegex(ValueError,'JSON 数字'): pagegen.build(inv,f,CATALOG)

    def test_equivalent_units_and_object_specific_missing(self):
        texts=['甲任务需两小时','甲任务需120分钟','乙任务时长未提供']
        blocks=[{'id':str(i),'text':s,'part':'document','paragraph':i+1,'location':'正文'} for i,s in enumerate(texts)]
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'a','warnings':[],'blocks':blocks}]}
        def ev(i): return [{'source_id':'d','block_id':str(i),'quote':texts[i]}]
        facts={'format':'simlox-word-facts/v1','facts':[
            {'table':'MissionType','field':'DURN','entity':'甲','value':2,'unit':'小时','source_value':'两小时','evidence':ev(0)},
            {'table':'MissionType','field':'DURN','entity':'甲','value':120,'unit':'分钟','source_value':'120分钟','evidence':ev(1)},
            {'table':'MissionType','field':'DURN','entity':'乙','state':'explicit_missing','evidence':ev(2)}]}
        page,c=pagegen.build(inv,facts,CATALOG)
        self.assertEqual(c['已提取'],1); self.assertEqual(c['明确未提供'],1)
        self.assertEqual(c.get('待核对',0),0)
        self.assertIn('甲',page); self.assertIn('乙',page)
        facts['facts'][2]['evidence']=ev(0)
        with self.assertRaisesRegex(ValueError,'明确未提供需要'): pagegen.build(inv,facts,CATALOG)

    def test_name_is_not_automatically_a_formal_identifier(self):
        text='站点名称是前沿站'
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'a','warnings':[],
            'blocks':[{'id':'b','text':text,'part':'document','paragraph':1,'location':'正文'}]}]}
        facts={'format':'simlox-word-facts/v1','facts':[{'table':'Station','field':'STID','entity':'前沿站',
            'value':'前沿站','evidence':[{'source_id':'d','block_id':'b','quote':text}]}]}
        page,c=pagegen.build(inv,facts,CATALOG)
        self.assertEqual(c['待确认'],1); self.assertIn('正式标识',page)

    def test_mixed_clock_basis_and_unverified_numeric_are_not_verified(self):
        from semantic_checks import equivalent
        self.assertFalse(equivalent({'value':2,'unit':'飞行小时'},{'value':120,'unit':'日历分钟'}))
        text='巡逻一小时'
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'a','warnings':[],
            'blocks':[{'id':'b','text':text,'part':'document','paragraph':1,'location':'正文'}]}]}
        f={'format':'simlox-word-facts/v1','facts':[{'table':'MissionType','field':'DURN','entity':'甲','value':1,'unit':'小时',
            'evidence':[{'source_id':'d','block_id':'b','quote':text}]}]}
        page,c=pagegen.build(inv,f,CATALOG)
        self.assertEqual(c['待确认'],1); self.assertIn('未完成机械核对',page)

    def test_chinese_fraction_and_percentage_grounding(self):
        text='提前半小时通知，去程占四分之一，无故障概率百分之十。'
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'a','warnings':[],
            'blocks':[{'id':'b','text':text,'part':'document','paragraph':1,'location':'正文'}]}]}
        evidence=[{'source_id':'d','block_id':'b','quote':text}]
        facts={'format':'simlox-word-facts/v1','facts':[
            {'table':'MissionType','field':'NOPER','entity':'甲','value':0.5,'unit':'小时','source_value':'半小时','evidence':evidence},
            {'table':'MissionType','field':'TFOUT','entity':'甲','value':0.25,'source_value':'四分之一','evidence':evidence},
            {'table':'ItemStructure','field':'NFFF','entity':'组件','value':0.1,'source_value':'百分之十','evidence':evidence}]}
        page,counts=pagegen.build(inv,facts,CATALOG)
        self.assertEqual(counts['已提取'],3)

    def test_number_without_its_claimed_unit_is_unverified(self):
        text='巡逻两小时，另有备件999件。'
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'a','warnings':[],
            'blocks':[{'id':'b','text':text,'part':'document','paragraph':1,'location':'正文'}]}]}
        facts={'format':'simlox-word-facts/v1','facts':[{'table':'MissionType','field':'DURN','entity':'甲',
            'value':999,'unit':'小时','source_value':'999','evidence':[{'source_id':'d','block_id':'b','quote':text}]}]}
        page,c=pagegen.build(inv,facts,CATALOG)
        self.assertEqual(c['待确认'],1)

    def test_rate_per_million_and_clock_are_checked(self):
        from semantic_checks import equivalent
        text='物项每百万飞行小时故障5000次；另一口径为5000 / 百万飞行小时。'
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'a','warnings':[],
            'blocks':[{'id':'b','text':text,'part':'document','paragraph':1,'location':'正文'}]}]}
        f={'format':'simlox-word-facts/v1','facts':[{'table':'Item','field':'FRT','entity':'组件',
           'value':5000,'unit':'/ 百万飞行小时','source_value':'5000 / 百万飞行小时',
           'evidence':[{'source_id':'d','block_id':'b','quote':text}]}]}
        _,c=pagegen.build(inv,f,CATALOG); self.assertEqual(c['已提取'],1)
        self.assertTrue(equivalent({'value':5000,'unit':'/ 百万飞行小时'},{'value':0.005,'unit':'/ 飞行小时'}))
        self.assertFalse(equivalent({'value':5000,'unit':'/ 百万飞行小时'},{'value':0.005,'unit':'/ 日历小时'}))
        f['facts'][0]['value']=999
        with self.assertRaisesRegex(ValueError,'不一致'):pagegen.build(inv,f,CATALOG)
        f['facts'][0]['value']=5000;f['facts'][0]['unit']='/ 百万日历小时'
        with self.assertRaisesRegex(ValueError,'计量基准'):pagegen.build(inv,f,CATALOG)

    def test_table_pair_and_reference_resolution_are_scoped(self):
        def block(id,text,loc):return {'id':id,'text':text,'part':'word/document.xml','paragraph':1,'location':loc}
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'a','warnings':[],
            'blocks':[block('a','资源标识','/表1行2列1'),block('b','地勤','/表1行2列2'),
                      block('c','资源为地勤','正文段落'),block('d','资源标识','/表1行3列1'),
                      block('e','错误值','/表1行4列2')]}]}
        def ev(*ids):return [{'source_id':'d','block_id':i,'quote':next(b['text'] for b in inv['sources'][0]['blocks'] if b['id']==i)} for i in ids]
        facts={'format':'simlox-word-facts/v1','facts':[
            {'table':'Resource','field':'RID','entity':'地勤','value':'地勤','evidence':ev('a','b')},
            {'table':'TaskResource','field':'RID','entity':'作业一','value':'地勤','evidence':ev('c')},
            {'table':'Resource','field':'RID','entity':'错误','value':'错误值','evidence':ev('d','e')}]}
        page,c=pagegen.build(inv,facts,CATALOG)
        self.assertEqual(c['已提取'],2);self.assertEqual(c['待确认'],1)
        self.assertIn('标识关联依据：Resource.RID',page)

    def test_ambiguous_namespaces_and_undeclared_reference_stay_pending(self):
        texts=['系统标识为相同','物项标识为相同','子物料或子块为相同','作业引用为不存在']
        blocks=[{'id':str(i),'text':v,'part':'document','paragraph':i+1,'location':'正文'} for i,v in enumerate(texts)]
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'a','warnings':[],'blocks':blocks}]}
        def ev(i):return [{'source_id':'d','block_id':str(i),'quote':texts[i]}]
        facts={'format':'simlox-word-facts/v1','facts':[
            {'table':'System','field':'SID','entity':'系统','value':'相同','identifier_evidence':texts[0],'evidence':ev(0)},
            {'table':'Item','field':'IID','entity':'物项','value':'相同','identifier_evidence':texts[1],'evidence':ev(1)},
            {'table':'RBDSeriesStructure','field':'SRBID','entity':'子块','value':'相同','evidence':ev(2)},
            {'table':'PMLocation','field':'TID','entity':'维修','value':'不存在','evidence':ev(3)}]}
        page,c=pagegen.build(inv,facts,CATALOG)
        self.assertEqual(c['已提取'],2);self.assertEqual(c['待确认'],2)
        self.assertIn('多个标识空间',page)

    def test_distribution_name_is_a_name_in_source_dictionary(self):
        blocks=[{'id':'a','text':'分布名称','part':'doc','paragraph':1,'location':'/表1行2列1'},
                {'id':'b','text':'分布一','part':'doc','paragraph':2,'location':'/表1行2列2'}]
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'a','warnings':[],'blocks':blocks}]}
        facts={'format':'simlox-word-facts/v1','facts':[{'table':'TimeDistributions','field':'DISTID','entity':'分布一','value':'分布一',
             'evidence':[{'source_id':'d','block_id':'a','quote':'分布名称'},{'source_id':'d','block_id':'b','quote':'分布一'}]}]}
        _,c=pagegen.build(inv,facts,CATALOG);self.assertEqual(c['已提取'],1)

    def test_v2_tentative_then_user_confirmed_with_provenance(self):
        texts=['这套初始方案的名称为方案甲。','飞机使用寿命方案甲。','另一架飞机使用寿命方案甲。','确认方案甲的正式标识是PL-17。']
        blocks=[{'id':str(i),'text':t,'part':'user-confirmation' if i==3 else 'document','paragraph':i+1,'location':'用户确认' if i==3 else '正文'} for i,t in enumerate(texts)]
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'资料','warnings':[],'blocks':blocks}]}
        def ev(i):return [{'source_id':'d','block_id':str(i),'quote':texts[i]}]
        facts={'format':'simlox-word-facts/v2','facts':[
          {'table':'Prelife','field':'PLID','entity':'方案甲','value':'方案甲','evidence':ev(0)},
          {'table':'SystemDeployment','field':'PLID','entity':'飞机A','value':'方案甲','evidence':ev(1)},
          {'table':'PrelifeData','field':'PLID','entity':'记录A','value':'方案甲','evidence':ev(2)}]}
        page,c=pagegen.build(inv,facts,CATALOG)
        self.assertEqual(c['暂定关联'],3);self.assertNotIn('用户确认正式标识',page)
        import re
        self.assertEqual(len(set(re.findall(r'tmp-[a-f0-9]{16}',page))),1)
        facts['identity_confirmations']=[{'table':'Prelife','field':'PLID','name':'方案甲','formal_id':'PL-17','evidence':ev(3)}]
        page,c=pagegen.build(inv,facts,CATALOG)
        self.assertEqual(c['已提取'],3);self.assertIn('用户确认正式标识：PL-17',page)
        facts['identity_confirmations'][0]['formal_id']='PL-99'
        with self.assertRaisesRegex(ValueError,'必须明确确认'):pagegen.build(inv,facts,CATALOG)
        facts['identity_confirmations'][0]['formal_id']='PL-17';facts['identity_confirmations'][0]['evidence']=ev(0)
        with self.assertRaisesRegex(ValueError,'独立用户确认'):pagegen.build(inv,facts,CATALOG)

    def test_v2_does_not_merge_same_name_in_ambiguous_scopes(self):
        texts=['初始方案的名称为同名。','另一初始方案的名称也为同名。','这里引用同名。']
        blocks=[{'id':str(i),'text':t,'part':'document','paragraph':i+1,'location':'正文'} for i,t in enumerate(texts)]
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'资料','warnings':[],'blocks':blocks}]}
        def ev(i):return [{'source_id':'d','block_id':str(i),'quote':texts[i]}]
        facts={'format':'simlox-word-facts/v2','facts':[
          {'table':'Prelife','field':'PLID','entity':'基地A','value':'同名','evidence':ev(0)},
          {'table':'Prelife','field':'PLID','entity':'基地B','value':'同名','evidence':ev(1)},
          {'table':'SystemDeployment','field':'PLID','entity':'飞机','value':'同名','evidence':ev(2)}]}
        page,c=pagegen.build(inv,facts,CATALOG)
        self.assertEqual(c['待确认'],3);self.assertEqual(c['暂定关联'],0)
        self.assertNotIn('tmp-',page)

    def test_v2_semantic_confirmation_requires_explicit_user_evidence(self):
        texts=['雷达组件无故障概率为0.1。','确认雷达组件的 NFFF 是 0.1。']
        blocks=[{'id':str(i),'text':t,'part':'user-confirmation' if i else 'document','paragraph':i+1,'location':'正文'} for i,t in enumerate(texts)]
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'资料','warnings':[],'blocks':blocks}]}
        def ev(i):return [{'source_id':'d','block_id':str(i),'quote':texts[i]}]
        facts={'format':'simlox-word-facts/v2','facts':[{'table':'ItemStructure','field':'NFFF','entity':'雷达组件','value':0.1,'source_value':'0.1','uncertain':True,'evidence':ev(0)}]}
        self.assertEqual(pagegen.build(inv,facts,CATALOG)[1]['待确认'],1)
        facts['field_confirmations']=[{'table':'ItemStructure','field':'NFFF','entity':'雷达组件','value':0.1,'evidence':ev(1)}]
        page,c=pagegen.build(inv,facts,CATALOG)
        self.assertEqual(c['已提取'],1);self.assertIn(texts[1],page)
        facts['field_confirmations'][0]['value']=0.2
        with self.assertRaises(ValueError):pagegen.build(inv,facts,CATALOG)

    def test_v2_distribution_name_alone_does_not_confirm_parameters(self):
        texts=['分布名称是规律甲。','分布标识为规律甲。','分布类型为固定分布。','参数是2小时。']
        blocks=[{'id':str(i),'text':t,'part':'document','paragraph':i+1,'location':'正文'} for i,t in enumerate(texts)]
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'文档','warnings':[],'blocks':blocks}]}
        def ev(i):return [{'source_id':'d','block_id':str(i),'quote':texts[i]}]
        facts={'format':'simlox-word-facts/v2','facts':[
          {'table':'MissionPreparation','field':'DURND','entity':'任务','value':'规律甲','evidence':ev(0)},
          {'table':'TimeDistributions','field':'DISTID','entity':'规律甲','value':'规律甲','identifier_evidence':texts[1],'evidence':ev(1)}]}
        page,c=pagegen.build(inv,facts,CATALOG)
        self.assertEqual(c['待确认'],1);self.assertIn('分布类型或该类型所需参数不完整',page)
        facts['facts'] += [
          {'table':'TimeDistributions','field':'BASED','entity':'规律甲','value':'固定分布','evidence':ev(2)},
          {'table':'TimeDistributions','field':'PARAM1','entity':'规律甲','value':2,'unit':'小时','source_value':'2小时','evidence':ev(3)}]
        self.assertEqual(pagegen.build(inv,facts,CATALOG)[1]['已提取'],4)

    def test_user_confirmation_is_separate_evidence_for_distribution(self):
        original='准备时间分布是准备分布甲'
        reply='分布标识为准备分布甲，分布类型为固定，参数为2小时。'
        def block(id,text,part,loc):
            return {'id':id,'text':text,'part':part,'paragraph':1,'location':loc}
        inv={'format':'word-source-inventory/v1','sources':[
            {'id':'doc','name':'需求.docx','warnings':[], 'blocks':[block('d',original,'document','正文')]},
            {'id':'answer','name':'用户确认','warnings':[], 'blocks':[block('a',reply,'user-confirmation','用户确认')]}]}
        def ev(source,id,text):return {'source_id':source,'block_id':id,'quote':text}
        facts={'format':'simlox-word-facts/v1','facts':[
            {'table':'MissionPreparation','field':'DURND','entity':'准备任务','value':'准备分布甲','evidence':[ev('doc','d',original)]},
            {'table':'TimeDistributions','field':'DISTID','entity':'准备分布甲','value':'准备分布甲',
             'identifier_evidence':'分布标识为准备分布甲','evidence':[ev('answer','a',reply)]},
            {'table':'TimeDistributions','field':'PARAM1','entity':'准备分布甲','value':2,'unit':'小时',
             'source_value':'2小时','evidence':[ev('answer','a',reply)]}]}
        before,_=pagegen.build(inv,{'format':'simlox-word-facts/v1','facts':facts['facts'][:1]},CATALOG)
        self.assertIn('分布引用未能唯一匹配',before)
        page,c=pagegen.build(inv,facts,CATALOG)
        self.assertEqual(c['已提取'],3)
        self.assertIn('需求.docx',page);self.assertIn('用户确认',page)
        self.assertIn('标识关联依据：TimeDistributions.DISTID',page)

    def test_distribution_reference_needs_definition(self):
        blocks=[{'id':'a','text':'分布名称','part':'doc','paragraph':1,'location':'/表1行2列1'},
                {'id':'b','text':'分布一','part':'doc','paragraph':2,'location':'/表1行2列2'},
                {'id':'c','text':'用时分布为分布一','part':'doc','paragraph':3,'location':'正文'},
                {'id':'d','text':'维修分布为分布二','part':'doc','paragraph':4,'location':'正文'}]
        inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'a','warnings':[],'blocks':blocks}]}
        def ev(i):return {'source_id':'d','block_id':i,'quote':next(b['text'] for b in blocks if b['id']==i)}
        facts={'format':'simlox-word-facts/v1','facts':[
            {'table':'TimeDistributions','field':'DISTID','entity':'分布一','value':'分布一','evidence':[ev('a'),ev('b')]},
            {'table':'MissionType','field':'DURND','entity':'任务','value':'分布一','evidence':[ev('c')]},
            {'table':'ItemRepair','field':'DIRPD','entity':'维修','value':'分布二','evidence':[ev('d')]}]}
        page,c=pagegen.build(inv,facts,CATALOG)
        self.assertEqual(c['已提取'],2);self.assertEqual(c['待确认'],1)
        self.assertIn('标识关联依据：TimeDistributions.DISTID',page)

    def test_word_facts_to_business_partial_vs_incomplete(self):
        proj = load('word_facts_to_business')
        # Partial Word doc: only core tables provided (most of 225 fields absent) -> still ready!
        partial_facts = {
            'format': 'simlox-word-facts/v2',
            'facts': [
                {'table': 'MissionType', 'field': 'MTID', 'entity': 'M1', 'value': 'M1'},
                {'table': 'MissionType', 'field': 'DURN', 'entity': 'M1', 'value': 2, 'unit': '小时'},
                {'table': 'MissionType', 'field': 'NOS', 'entity': 'M1', 'value': 1},
                {'table': 'Station', 'field': 'STID', 'entity': 'S1', 'value': 'S1'},
                {'table': 'SystemDeployment', 'field': 'SID', 'entity': 'F1', 'value': 'F1'},
                {'table': 'SystemDeployment', 'field': 'USTID', 'entity': 'F1', 'value': 'S1'},
                {'table': 'SystemDeployment', 'field': 'QTYPS', 'entity': 'F1', 'value': 4},
            ],
        }
        biz, ledger = proj.convert_word_facts(partial_facts, CATALOG, duration_minutes=1440)
        self.assertEqual(biz['version'], 'aircraft-business-ir/v1')
        self.assertTrue(ledger['readiness']['ready_for_compiler_check'])
        self.assertEqual(len(biz['payload']['sections']['aircraft']['collections']['assets']), 4)
        self.assertGreater(ledger['readiness']['optional_tables_not_provided_count'], 30)

        # Incomplete Word doc: missing mission duration & has unconfirmed fact -> blocked with diagnostics
        incomplete_facts = {
            'format': 'simlox-word-facts/v2',
            'facts': [
                {'table': 'MissionType', 'field': 'MTID', 'entity': 'M1', 'value': 'M1'},
                {'table': 'Item', 'field': 'FRT', 'entity': 'I1', 'value': 10, 'uncertain': True},
            ],
        }
        _, ledger2 = proj.convert_word_facts(incomplete_facts, CATALOG)
        self.assertFalse(ledger2['readiness']['ready_for_compiler_check'])
        self.assertEqual(ledger2['readiness']['unconfirmed_count'], 1)
        self.assertTrue(any('DURN' in m for m in ledger2['readiness']['missing_required']))
        self.assertTrue(any('SimulationHorizon' in m for m in ledger2['readiness']['missing_required']))

    def test_pm_tolerance_ratio_derivation_unilateral_rejection_and_confirmation(self):
        blocks = [
            {'id': 'b1', 'text': '每（100±10）飞行小时', 'part': 'doc', 'paragraph': 1, 'location': '表1'},
            {'id': 'b2', 'text': '每1年±1个月', 'part': 'doc', 'paragraph': 2, 'location': '表1'},
            {'id': 'b3', 'text': '每（100+10）发动机工作小时', 'part': 'doc', 'paragraph': 3, 'location': '表1'},
            {'id': 'u1', 'text': '确认PM-100的ATIM提前比例按容差换算为0.1', 'part': 'user-confirmation', 'paragraph': 1, 'location': '用户确认'},
        ]
        inv = {'format': 'word-source-inventory/v1', 'sources': [
            {'id': 'd1', 'name': '活动', 'warnings': [], 'blocks': blocks[:3]},
            {'id': 'u', 'name': '用户确认', 'warnings': [], 'blocks': blocks[3:]},
        ]}
        ev = lambda sid, bid: {'source_id': sid, 'block_id': bid, 'quote': next(b['text'] for b in blocks if b['id'] == bid)}
        facts = {
            'format': 'simlox-word-facts/v2',
            'facts': [
                {'table': 'MaterielPM', 'field': 'ATIM', 'entity': 'PM-100', 'value': 0.1, 'source_value': '每（100±10）飞行小时', 'uncertain': True, 'evidence': [ev('d1', 'b1')]},
                {'table': 'MaterielPM', 'field': 'DTIM', 'entity': 'PM-100', 'value': 0.1, 'source_value': '每（100±10）飞行小时', 'uncertain': True, 'evidence': [ev('d1', 'b1')]},
                {'table': 'MaterielPM', 'field': 'ATIM', 'entity': 'PM-1Y', 'value': 0.0833, 'source_value': '每1年±1个月', 'uncertain': True, 'evidence': [ev('d1', 'b2')]},
                {'table': 'MaterielPM', 'field': 'DTIM', 'entity': 'PM-ENG-100', 'value': 0.1, 'source_value': '每（100+10）发动机工作小时', 'uncertain': True, 'evidence': [ev('d1', 'b3')]},
            ],
        }
        page, c = pagegen.build(inv, facts, CATALOG)
        self.assertEqual(c['待确认'], 4)
        self.assertIn('由原文周期容差自动换算的候选比例', page)

        # Unilateral +10 cannot auto-derive ATIM
        bad_unilateral = {
            'format': 'simlox-word-facts/v2',
            'facts': [
                {'table': 'MaterielPM', 'field': 'ATIM', 'entity': 'PM-ENG-100', 'value': 0.1, 'source_value': '每（100+10）发动机工作小时', 'uncertain': True, 'evidence': [ev('d1', 'b3')]},
            ],
        }
        with self.assertRaises(ValueError):
            pagegen.build(inv, bad_unilateral, CATALOG)

        # Wrong ratio value rejected
        bad_ratio = {
            'format': 'simlox-word-facts/v2',
            'facts': [
                {'table': 'MaterielPM', 'field': 'ATIM', 'entity': 'PM-100', 'value': 0.2, 'source_value': '每（100±10）飞行小时', 'uncertain': True, 'evidence': [ev('d1', 'b1')]},
            ],
        }
        with self.assertRaises(ValueError):
            pagegen.build(inv, bad_ratio, CATALOG)

        # User confirmation promotes derived candidate to 已提取
        facts_confirmed = dict(facts)
        facts_confirmed['field_confirmations'] = [
            {'table': 'MaterielPM', 'field': 'ATIM', 'entity': 'PM-100', 'value': 0.1, 'evidence': [ev('u', 'u1')]},
        ]
        _, c2 = pagegen.build(inv, facts_confirmed, CATALOG)
        self.assertEqual(c2['已提取'], 1)
        self.assertEqual(c2['待确认'], 3)


if __name__ == '__main__': unittest.main()
