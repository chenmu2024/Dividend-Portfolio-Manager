import unittest
from copy import deepcopy
from analytics_v5 import valuation,overlap,backtest

BASE={'mode':'fixture','source':'synthetic unit tests only','asof':'2026-12-15'}
def val():
    return dict(BASE,metric='pe',basis='consistent synthetic PE',current=13,history=[{'date':f'{2023+i//12}-{i%12+1:02d}-01','value':i+1} for i in range(30)])
def ov():
    return dict(BASE,funds=[{'id':'A','date':BASE['asof'],'source':'fixture','allocation':.5,'holdings':[{'code':'x','industry':'bank','weight':.4},{'code':'y','industry':'utility','weight':.3}]},{'id':'B','date':BASE['asof'],'source':'fixture','allocation':.3,'holdings':[{'code':'x','industry':'bank','weight':.2},{'code':'z','industry':'manufacturing','weight':.5}]}])
def bt():
    return dict(BASE,basis='total_return_nav',initial=100,monthly_contribution=10,weights={'a':.5,'b':.5},rebalance='monthly',returns=[{'month':'2026-01','returns':{'a':.2,'b':0}},{'month':'2026-02','returns':{'a':-.2,'b':0}}])
class Tests(unittest.TestCase):
    def test_rank(self): self.assertAlmostEqual(valuation(val())['percentile'],12.5/30)
    def test_short(self):
        d=val();d['history']=d['history'][:3];self.assertIsNone(valuation(d)['percentile'])
    def test_future(self):
        d=val();d['history'][0]['date']=d['asof']
        with self.assertRaises(ValueError):valuation(d)
    def test_duplicate(self):
        d=val();d['history'].append(d['history'][0])
        with self.assertRaises(ValueError):valuation(d)
    def test_negative_excluded(self):
        d=val();d['history'][2]['value']=-1;self.assertEqual(valuation(d)['excluded'],1)
    def test_overlap(self):
        r=overlap(ov());self.assertAlmostEqual(r['pairs'][0]['disclosed_overlap'],.2);self.assertAlmostEqual(r['industry_exposure']['bank'],.26);self.assertAlmostEqual(r['unclassified_portfolio_weight'],.44)
    def test_mixed_dates(self):
        d=ov();d['funds'][1]['date']='2026-06-30'
        with self.assertRaises(ValueError):overlap(d)
    def test_weight(self):
        d=ov();d['funds'][0]['holdings'][0]['weight']=.9
        with self.assertRaises(ValueError):overlap(d)
    def test_sector_conflict(self):
        d=ov();d['funds'][1]['holdings'][0]['industry']='other'
        with self.assertRaises(ValueError):overlap(d)
    def test_monthly(self):
        r=backtest(bt());self.assertAlmostEqual(r['final_value'],117.9);self.assertEqual(r['invested'],120);self.assertAlmostEqual(r['total_time_weighted_return'],-.01);self.assertAlmostEqual(r['month_end_max_drawdown'],-.1);self.assertIsNone(r['annualized_time_weighted_return'])
    def test_no_rebalance(self):
        d=bt();d['rebalance']='never';self.assertAlmostEqual(backtest(d)['final_value'],116.8)
    def test_gap(self):
        d=bt();d['returns'][1]['month']='2026-03'
        with self.assertRaises(ValueError):backtest(d)
    def test_missing(self):
        d=bt();del d['returns'][1]['returns']['b']
        with self.assertRaises(ValueError):backtest(d)
    def test_incomplete_month(self):
        d=bt();d['returns'][0]['month']='2026-11';d['returns'][1]['month']='2026-12'
        with self.assertRaises(ValueError):backtest(d)
    def test_price_returns(self):
        d=bt();d['basis']='price'
        with self.assertRaises(ValueError):backtest(d)
    def test_invalid_weights(self):
        d=bt();d['weights']['a']=.8
        with self.assertRaises(ValueError):backtest(d)
if __name__=='__main__':unittest.main()
