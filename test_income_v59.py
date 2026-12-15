import unittest
from copy import deepcopy
from income_v59 import income,scenarios,CODES
F={'schema':1,'unit':'CNY_per_fund_unit','status':'crosschecked_public_lists_not_official_full_audit','coverage_start':'2018-12-01','coverage_end':'2026-11-30','funds':{c:{'sources':['https://a.example','https://b.example'],'events':[]} for c in CODES}}
A={'funds':{c:{'events':[]} for c in CODES}}
Q={c:{'date':'2026-11-30','nav':10} for c in CODES}
class Tests(unittest.TestCase):
    def test_zero_income(self):
        rows=income(F,A,Q);r=scenarios(rows)
        self.assertEqual(r[0]['annual_cash'],0);self.assertIsNone(r[0]['goal_capital'])
    def test_year_window(self):
        f=deepcopy(F);f['funds']['511010']['events']=[{'ex_date':'2025-11-30','cash_per_unit':1},{'ex_date':'2025-12-01','cash_per_unit':.1},{'ex_date':'2026-11-30','cash_per_unit':.3}]
        r=income(f,A,Q)[2];self.assertAlmostEqual(r['cash_per_unit'],.4);self.assertEqual(r['events'],2)
    def test_split(self):
        f=deepcopy(F);a=deepcopy(A)
        f['funds']['512890']['events']=[{'ex_date':'2026-01-01','cash_per_unit':.4}]
        a['funds']['512890']['events']=[{'date':'2026-06-01','ratio':2}]
        self.assertAlmostEqual(income(f,a,Q)[0]['cash_per_unit'],.2)
    def test_same_day_split(self):
        f=deepcopy(F);a=deepcopy(A)
        f['funds']['512890']['events']=[{'ex_date':'2026-01-01','cash_per_unit':.4}]
        a['funds']['512890']['events']=[{'date':'2026-01-01','ratio':2}]
        with self.assertRaises(ValueError):income(f,a,Q)
    def test_nav_date(self):
        q=deepcopy(Q);q['512890']['date']='2026-11-27'
        with self.assertRaises(ValueError):income(F,A,q)
    def test_income_scenario(self):
        r=scenarios([{'code':c,'cash_yield_nav':.04} for c in CODES])[1]
        self.assertAlmostEqual(r['annual_cash'],40000);self.assertAlmostEqual(r['goal_capital'],3000000)
        self.assertAlmostEqual(r['cuts'][0]['annual_cash'],32000)
        self.assertAlmostEqual(r['cuts'][0]['goal_capital'],3750000)
if __name__=='__main__':unittest.main()
