import unittest
from portfolio_daily_v74 import simulate
class Tests(unittest.TestCase):
    def test_cash(self):
        s={'a':{1:10,2:9,3:10}};e={'a':{2:1}}
        self.assertAlmostEqual(simulate(s,{'a':1},e,False)['total_return'],.1)
        self.assertAlmostEqual(simulate(s,{'a':1},e,True)['total_return'],1/9)
    def test_drawdown(self):
        self.assertAlmostEqual(simulate({'a':{1:10,2:8,3:10}},{'a':1},{'a':{}},False)['max_drawdown'],-.2)
    def test_calendar(self):
        with self.assertRaises(ValueError):simulate({'a':{1:1,2:1},'b':{1:1,3:1}},{'a':.5,'b':.5},{},False)
