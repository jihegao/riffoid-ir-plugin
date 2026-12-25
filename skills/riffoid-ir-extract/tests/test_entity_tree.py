import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from entity_tree import make_tree


class EntityTreeTests(unittest.TestCase):
    def facts(self, specs):
        return [dict(table=t, entity=e, field=f, value=v, _raw_index=i, **extra)
                for i, (t, e, f, v, extra) in enumerate(specs)]

    def test_tree_uses_explicit_relations_and_separates_stock(self):
        specs = [('System','A','SID','A',{}), ('System','A','DESCR','飞机',{}),
                 ('Item','P','IID','P',{}), ('Item','P','DESCR','部件',{}),
                 ('ItemStructure','装用','IID','P',{}), ('ItemStructure','装用','MID','A',{}),
                 ('ItemStructure','装用','QTYPM',4,{}), ('Station','B','STID','B',{}),
                 ('StockAllocation','库存','STID','B',{}), ('StockAllocation','库存','IID','P',{}),
                 ('StockAllocation','库存','ISTOH',6,{})]
        page = make_tree(self.facts(specs), {})
        self.assertIn('飞机与装备', page)
        self.assertIn('每父项 4 件', page)
        self.assertIn('库存备件：部件（P） · 在手 6', page)
        self.assertIn('待确认归属（0）', page)
        self.assertLess(page.index('每父项 4 件'), page.index('<summary>基地'))
        self.assertGreater(page.index('库存备件：'), page.index('<summary>基地'))

    def test_ambiguous_parent_does_not_become_a_link_and_is_escaped(self):
        specs = [('System','A','SID','A',{}), ('Item','P','IID','P',{}),
                 ('ItemStructure','关系<script>','IID','P',{}),
                 ('ItemStructure','关系<script>','MID','A',{'uncertain':True})]
        page = make_tree(self.facts(specs), {})
        self.assertIn('待确认归属（1）', page)
        self.assertNotIn('<script>', page)
        self.assertIn('关系&lt;script&gt;', page)

    def test_conflicting_parent_does_not_link(self):
        specs = [('System','A','SID','A',{}), ('System','B','SID','B',{}),
                 ('Item','P','IID','P',{}), ('ItemStructure','关系','IID','P',{}),
                 ('ItemStructure','关系','MID','A',{}), ('ItemStructure','关系','MID','B',{})]
        self.assertIn('待确认归属（1）', make_tree(self.facts(specs), {}))

if __name__ == '__main__':
    unittest.main()
