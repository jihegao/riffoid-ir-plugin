import importlib.util
import json
from pathlib import Path
from unittest import TestCase, mock
from tempfile import TemporaryDirectory
from docx import Document

ROOT = Path(__file__).resolve().parents[1]
def load(name):
 spec=importlib.util.spec_from_file_location(name,ROOT/'scripts'/f'{name}.py')
 mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
reader=load('read_word_sources');pagegen=load('create_requirements_review');project=load('word_facts_to_business')
CATALOG=json.loads((ROOT/'references/simlox-field-catalog.json').read_text(encoding='utf-8'))

class FixTests(TestCase):
 def test_page_shows_projection_and_rejects_stale_ledger(self):
  quote='任务时长2小时';inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'x','warnings':[],'blocks':[{'id':'b','text':quote,'part':'doc','paragraph':1,'location':'正文'}]}]}
  f={'table':'MissionType','field':'DURN','entity':'M','value':2,'unit':'小时','source_value':'2小时','evidence':[{'source_id':'d','block_id':'b','quote':quote}]}
  facts={'format':'simlox-word-facts/v2','facts':[f]};_,ledger=project.convert_word_facts(facts,CATALOG,inventory=inv)
  page,_=pagegen.build(inv,facts,CATALOG,ledger=ledger)
  self.assertIn('Business IR：',page)
  facts['facts'][0]['value']=3
  with self.assertRaisesRegex(ValueError,'不匹配'):pagegen.build(inv,facts,CATALOG,ledger=ledger)
 def test_user_column_confirmation_is_scoped_and_grounded(self):
  with TemporaryDirectory() as temp:
   doc=Document();t=doc.add_table(rows=2,cols=1);t.cell(0,0).text='参数1';t.cell(1,0).text='4'
   path=Path(temp)/'x.docx';doc.save(path);source=reader.read_document(path,'d')
   value=next(b for b in source['blocks'] if b['text']=='4')
   answer='问题：表1参数一无单位？答复：参数一为均值（小时）'
   user={'id':'u','name':'确认','warnings':[],'blocks':[{'id':'u1','text':answer,'part':'user-confirmation','paragraph':1,'location':'用户确认'}]}
   inventory={'format':'word-source-inventory/v1','sources':[source,user]}
   fact={'table':'TimeDistributions','field':'PARAM1','entity':'D1','value':4,'unit':'小时','source_value':'4','note':'用户确认，原表无单位，待确认','evidence':[{'source_id':'d','block_id':value['id'],'quote':'4'}]}
   c={'table':'TimeDistributions','field':'PARAM1','scope':{'source_id':'d','table':'/表1','column':1},'unit':'小时','meaning':'均值','evidence':[{'source_id':'u','block_id':'u1','quote':answer}]}
   facts={'format':'simlox-word-facts/v2','facts':[fact],'column_confirmations':[c]}
   _,counts=pagegen.build(inventory,facts,CATALOG);self.assertEqual(counts['已提取'],1)
   _,ledger=project.convert_word_facts(facts,CATALOG,inventory=inventory);self.assertNotEqual(ledger['fields'][0]['status'],'unconfirmed')
   _,ledger=project.convert_word_facts(facts,CATALOG);self.assertEqual(ledger['fields'][0]['status'],'unconfirmed')
   c['scope']['column']=2
   with self.assertRaisesRegex(ValueError,'表头'):pagegen.build(inventory,facts,CATALOG)

 def test_conflicting_values_are_not_projected(self):
  facts={'format':'simlox-word-facts/v2','facts':[{'table':'MissionType','field':'DURN','entity':'M','value':1,'unit':'小时','source_value':'1小时','evidence':[{'quote':'1小时'}]}, {'table':'MissionType','field':'DURN','entity':'M','value':2,'unit':'小时','source_value':'2小时','evidence':[{'quote':'2小时'}]}]}
  _,ledger=project.convert_word_facts(facts,CATALOG)
  self.assertEqual([x['status'] for x in ledger['fields']],['unconfirmed','unconfirmed'])

 def test_user_source_selection_preserves_other_value(self):
  texts=['6 小时','4 小时','问题：PM-FH-100 工时不同；答复：以表1为准']
  blocks=[{'id':'a','text':texts[0],'part':'doc','paragraph':1,'location':'/表1行2列4'}, {'id':'b','text':texts[1],'part':'doc','paragraph':2,'location':'/表5行2列4'}]
  u={'id':'u','text':texts[2],'part':'user-confirmation','paragraph':1,'location':'用户确认'}
  inv={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'原文','warnings':[],'blocks':blocks},{'id':'user','name':'用户','warnings':[],'blocks':[u]}]}
  def fact(block,value):return {'table':'PMLocation','field':'PMT','entity':'PM-FH-100 @ ST-X','value':value,'unit':'小时','source_value':texts[block],'evidence':[{'source_id':'d','block_id':blocks[block]['id'],'quote':texts[block]}]}
  facts={'format':'simlox-word-facts/v2','facts':[fact(0,6),fact(1,4)],'field_selections':[{'table':'PMLocation','field':'PMT','entity':'PM-FH-100 @ ST-X','scope':{'source_id':'d','location':'/表1'},'evidence':[{'source_id':'user','block_id':'u','quote':texts[2]}]}]}
  page,counts=pagegen.build(inv,facts,CATALOG);self.assertEqual(counts['已提取'],1);self.assertIn('未采用该来源值',page)
  _,ledger=project.convert_word_facts(facts,CATALOG,inventory=inv)
  self.assertIn(ledger['fields'][0]['status'],('mapped','business_ir_extended'));self.assertEqual(ledger['fields'][1]['status'],'superseded')
  facts['field_selections'][0]['scope']['location']='/表5'
  with self.assertRaisesRegex(ValueError,'未明确'):pagegen.build(inv,facts,CATALOG)
 def test_interval_base_and_header_code(self):
  from semantic_checks import inspect_numeric
  quote='每（100±10）飞行小时'
  fact={'table':'MaterielPM','field':'PMINT','value':100,'unit':'飞行小时','source_value':quote}
  self.assertEqual(inspect_numeric(fact,[quote]),'verified')
  fact['value']=10
  with self.assertRaises(ValueError):inspect_numeric(fact,[quote])
  fact['value']=100;fact['unit']='日历小时'
  self.assertEqual(inspect_numeric(fact,[quote]),'unverified')
  with TemporaryDirectory() as temp:
   doc=Document();t=doc.add_table(rows=2,cols=2)
   t.cell(0,0).text='类别代码';t.cell(1,0).text='TC-X';t.cell(0,1).text='层级代码';t.cell(1,1).text='TL-X'
   path=Path(temp)/'x.docx';doc.save(path);source=reader.read_document(path,'d');inv={'format':'word-source-inventory/v1','sources':[source]}
   def f(field,val):
    b=next(x for x in source['blocks'] if x['text']==val)
    return {'table':'Tasks','field':field,'entity':'task1','value':val,'evidence':[{'source_id':'d','block_id':b['id'],'quote':val}]}
   page,c=pagegen.build(inv,{'format':'simlox-word-facts/v2','facts':[f('TCID','TC-X'),f('TLID','TL-X')]},CATALOG)
   self.assertEqual(c['已提取'],2)
   self.assertIn('类别代码',page)
 def test_header_value_and_references_have_source_evidence(self):
  with TemporaryDirectory() as temp:
   doc=Document();t=doc.add_table(rows=2,cols=2)
   t.cell(0,0).text='任务类型标识';t.cell(0,1).text='任务说明';t.cell(1,0).text='M2';t.cell(1,1).text='练习'
   path=Path(temp)/'x.docx';doc.save(path);source=reader.read_document(path,'d')
   cell=next(b for b in source['blocks'] if b['text']=='M2');header=next(b for b in source['blocks'] if b['text']=='任务类型标识')
   inv={'format':'word-source-inventory/v1','sources':[source]}
   fact={'table':'MissionType','field':'MTID','entity':'M2','value':'M2','evidence':[{'source_id':'d','block_id':cell['id'],'quote':'M2'}]}
   page,c=pagegen.build(inv,{'format':'simlox-word-facts/v2','facts':[fact]},CATALOG)
   self.assertEqual(c['已提取'],1);self.assertIn(header['text'],page);self.assertIn('同表表头与数据列',page)
   # A value in another column or a duplicate/merged header is not a declaration.
   cell['location']='/表1行2列2'
   _,c=pagegen.build(inv,{'format':'simlox-word-facts/v2','facts':[fact]},CATALOG)
   self.assertEqual(c['暂定关联'],1)
   cell['location']='/表1行2列1';cell['simple_table']=False
   _,c=pagegen.build(inv,{'format':'simlox-word-facts/v2','facts':[fact]},CATALOG)
   self.assertEqual(c['暂定关联'],1)

 def test_merged_table_is_not_auto_linked(self):
  with TemporaryDirectory() as temp:
   doc=Document();t=doc.add_table(rows=2,cols=2);t.cell(0,0).merge(t.cell(0,1)).text='任务类型标识';t.cell(1,0).text='M2'
   path=Path(temp)/'x.docx';doc.save(path);source=reader.read_document(path,'d')
   self.assertTrue(all(b['simple_table'] is False for b in source['blocks']))
   cell=next(b for b in source['blocks'] if b['text']=='M2')
   fact={'table':'MissionType','field':'MTID','entity':'M2','value':'M2','evidence':[{'source_id':'d','block_id':cell['id'],'quote':'M2'}]}
   _,c=pagegen.build({'format':'word-source-inventory/v1','sources':[source]},{'format':'simlox-word-facts/v2','facts':[fact]},CATALOG)
   self.assertEqual(c['暂定关联'],1)

 def test_candidate_cannot_enter_projection_without_valid_confirmation(self):
  quote='每（100±10）飞行小时';ev={'source_id':'d','block_id':'b','quote':quote}
  fact={'table':'MaterielPM','field':'ATIM','entity':'PM-100','value':0.1,'source_value':quote,'evidence':[ev]}
  facts={'format':'simlox-word-facts/v2','facts':[fact]}
  _,ledger=project.convert_word_facts(facts,CATALOG)
  self.assertEqual(ledger['fields'][0]['status'],'unconfirmed')
  self.assertEqual(pagegen.build({'format':'word-source-inventory/v1','sources':[{'id':'d','name':'x','warnings':[],'blocks':[{'id':'b','text':quote,'part':'doc','paragraph':1,'location':'正文'}]}]},facts,CATALOG)[1]['待确认'],1)
  # A forged or unverifiable confirmation must not promote the candidate.
  facts['field_confirmations']=[{'table':'MaterielPM','field':'ATIM','entity':'PM-100','value':0.1,'evidence':[{'source_id':'u','block_id':'u1','quote':'确认PM-100的ATIM为0.1'}]}]
  _,ledger=project.convert_word_facts(facts,CATALOG);self.assertEqual(ledger['fields'][0]['status'],'unconfirmed')
  inventory={'format':'word-source-inventory/v1','sources':[{'id':'d','name':'x','warnings':[],'blocks':[{'id':'b','text':quote,'part':'doc','paragraph':1,'location':'正文'}]},{'id':'u','name':'用户','warnings':[],'blocks':[{'id':'u1','text':'确认PM-100的ATIM为0.1','part':'user-confirmation','paragraph':1,'location':'确认'}]}]}
  _,ledger=project.convert_word_facts(facts,CATALOG,inventory=inventory)
  self.assertNotEqual(ledger['fields'][0]['status'],'unconfirmed')
  inventory['sources'][1]['blocks'][0]['part']='doc'
  with self.assertRaisesRegex(ValueError,'用户确认'):project.convert_word_facts(facts,CATALOG,inventory=inventory)

 def test_open_uses_native_file_association_on_windows(self):
  if pagegen.os.name!='nt':self.skipTest('Windows-specific')
  with TemporaryDirectory() as temp:
   target=Path(temp)/'中文目录'/'需求.html';target.parent.mkdir();target.write_text('ok',encoding='utf-8')
   with mock.patch.object(pagegen.os,'startfile') as start, mock.patch.object(pagegen.webbrowser,'open') as web:
    self.assertTrue(pagegen.request_open(target));start.assert_called_once_with(str(target.resolve()));web.assert_not_called()
