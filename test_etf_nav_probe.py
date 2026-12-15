import datetime as dt, unittest
from etf_nav_probe import cash_events,compute,reviewed_cash
ASOF=dt.date(2026,12,15)
def rows():
    start=dt.date(2025,1,1)
    return [{'净值日期':(start+dt.timedelta(days=i)).isoformat(),'单位净值':1.,'日增长率':0.} for i in range(300)]
class Tests(unittest.TestCase):
    def test_cash_wording(self):
        self.assertEqual(cash_events([{'除息日':'2025-04-01','每份分红':'每份派现金0.05元'}],ASOF),{dt.date(2025,4,1):.05})
    def test_per_ten_numeric(self):
        self.assertAlmostEqual(cash_events([{'除息日':'2025-04-01','每10份分红':.35}],ASOF)[dt.date(2025,4,1)],.035)
    def test_per_ten_string(self):
        self.assertAlmostEqual(cash_events([{'除息日':'2025-04-01','每10份分红':'每10份派现金0.35元'}],ASOF)[dt.date(2025,4,1)],.035)
    def test_conflicting_fields(self):
        with self.assertRaises(ValueError):cash_events([{'除息日':'2025-04-01','每10份分红':.35,'每份分红':'每份派现金0.35元'}],ASOF)
    def test_unknown_per_ten_wording(self):
        with self.assertRaises(ValueError):cash_events([{'除息日':'2025-04-01','每10份分红':'每份派现金0.35元'}],ASOF)
    def test_wrong_unit(self):
        with self.assertRaises(ValueError):cash_events([{'除息日':'2025-04-01','每份分红':'每10份派0.05元'}],ASOF)
    def test_duplicate_cash(self):
        r={'除息日':'2025-04-01','每份分红':'每份派现金0.05元'}
        with self.assertRaises(ValueError):cash_events([r,r],ASOF)
    def test_cash_neutral(self):
        r=rows()
        for x in r[10:]:x['单位净值']=.95
        out=compute(r,{dt.date(2025,1,11):.05},ASOF)
        self.assertEqual(out['status'],'provider_reconciled_proxy')
        self.assertTrue(all(x['return']==0 for x in out['monthly']))
    def test_unexplained_drop(self):
        r=rows();r[10]['单位净值']=.95
        with self.assertRaises(ValueError):compute(r,{},ASOF)
    def test_reviewed_split(self):
        r=rows()
        for x in r[10:]:x['单位净值']=.5
        r[10]['日增长率']=-50
        action={dt.date(2025,1,11):{'ratio':2,'post_nav':.5,'source':'fixture'}}
        out=compute(r,{},ASOF,reviewed_splits=action)
        self.assertEqual(len(out['reviewed_splits_applied']),1)
        self.assertTrue(all(x['return']==0 for x in out['monthly']))
    def test_reviewed_split_wrong_nav(self):
        r=rows()
        action={dt.date(2025,1,11):{'ratio':2,'post_nav':.5,'source':'fixture'}}
        with self.assertRaises(ValueError):compute(r,{},ASOF,reviewed_splits=action)
    def test_split_and_cash_conflict(self):
        action={dt.date(2025,1,11):{'ratio':2,'post_nav':1.,'source':'fixture'}}
        with self.assertRaises(ValueError):compute(rows(),{dt.date(2025,1,11):.1},ASOF,reviewed_splits=action)
    def test_reviewed_cash(self):
        d={'schema':1,'unit':'CNY_per_fund_unit','status':'crosschecked_public_lists_not_official_full_audit','coverage_start':'2025-01-01','coverage_end':'2025-12-31','funds':{'X':{'sources':['https://a.example','https://b.example'],'events':[{'ex_date':'2025-06-01','cash_per_unit':.1}]}}}
        self.assertEqual(reviewed_cash(d,'X',dt.date(2025,1,1),dt.date(2025,12,31)),{dt.date(2025,6,1):.1})
        with self.assertRaises(ValueError):reviewed_cash(d,'X',dt.date(2025,1,1),dt.date(2026,1,1))
        d['funds']['X']['events']*=2
        with self.assertRaises(ValueError):reviewed_cash(d,'X',dt.date(2025,1,1),dt.date(2025,12,31))
    def test_split(self):
        with self.assertRaises(ValueError):compute(rows(),{},ASOF,True)
    def test_missing_growth(self):
        r=rows();r[4]['日增长率']=None
        with self.assertRaises(ValueError):compute(r,{},ASOF)
    def test_duplicate_date(self):
        r=rows();r.append(r[0])
        with self.assertRaises(ValueError):compute(r,{},ASOF)
if __name__=='__main__':unittest.main()
