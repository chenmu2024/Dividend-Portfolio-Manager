import unittest
from holdings_probe_v68 import parse
class Tests(unittest.TestCase):
    def rows(self,label='2026年3季度股票投资明细'):
        return [{'季度':label,'股票代码':str(i).zfill(6),'占净值比例':3} for i in range(1,11)]
    def test_full_label(self):
        self.assertEqual(len(parse(self.rows())),10)
    def test_short_label(self):
        self.assertEqual(len(parse(self.rows('2026年3季度'))),10)
    def test_wrong_quarter(self):
        with self.assertRaises(ValueError):parse(self.rows('2026年2季度股票投资明细'))
    def test_duplicate(self):
        r=self.rows()
        with self.assertRaises(ValueError):parse(r+[r[0]])
    def test_weight(self):
        r=self.rows();r[0]['占净值比例']=100
        with self.assertRaises(ValueError):parse(r)

    def test_rounded_zero(self):
        r=self.rows();r[0]['占净值比例']=0
        self.assertEqual(parse(r)[0]['weight'],0)
    def test_missing_weight(self):
        r=self.rows();r[0]['占净值比例']=float('nan')
        with self.assertRaises(ValueError):parse(r)
    def test_negative_weight(self):
        r=self.rows();r[0]['占净值比例']=-1
        with self.assertRaises(ValueError):parse(r)
