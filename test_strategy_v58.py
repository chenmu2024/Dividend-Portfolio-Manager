import unittest
from strategy_v58 import simulate,allocate

W={'a':.7,'b':.3}
R=[{'month':'2025-01','returns':{'a':.1,'b':0}},{'month':'2025-02','returns':{'a':-.1,'b':0}}]
class Tests(unittest.TestCase):
    def test_cash_and_fee(self):
        r=simulate([{'month':'2025-01','returns':{'a':0,'b':0}}],W,monthly=100,fee=.01)
        self.assertAlmostEqual(r['final_value'],100/1.01)
        self.assertAlmostEqual(r['fees']+r['final_value'],100)
    def test_no_sales(self):
        for policy in ('fixed','gap'):
            r=simulate(R,W,policy=policy)
            self.assertEqual(r['sell_notional'],0)
    def test_rebalance_self_financing(self):
        n,b,s,c,reb=allocate({'a':90,'b':10},0,W,.01,'monthly','2025-01',.05)
        self.assertTrue(reb);self.assertAlmostEqual(sum(n.values())+c,100)
        self.assertAlmostEqual(n['a']/sum(n.values()),.7)
        self.assertAlmostEqual(c,(b+s)*.01)
    def test_fixed_known_result(self):
        r=simulate(R,W,monthly=100,fee=0,policy='fixed')
        self.assertAlmostEqual(r['final_value'],192.3)
        self.assertEqual(r['invested'],200)
    def test_gap_prior_information(self):
        n,b,s,c,reb=allocate({'a':90,'b':10},100,W,0,'gap','2025-01',.05)
        self.assertAlmostEqual(n['a'],140);self.assertAlmostEqual(n['b'],60)
        self.assertEqual(s,0)
    def test_threshold(self):
        n,b,s,c,reb=allocate({'a':90,'b':10},0,W,0,'threshold','2025-02',.05)
        self.assertTrue(reb);self.assertAlmostEqual(s,20)
        self.assertFalse(allocate({'a':72,'b':28},0,W,0,'threshold','2025-02',.05)[-1])
    def test_contributions_not_returns(self):
        r=simulate([{'month':'2025-01','returns':{'a':0,'b':0}},{'month':'2025-02','returns':{'a':0,'b':0}}],W,fee=0)
        self.assertEqual(r['path'][-1]['wealth_index'],1);self.assertEqual(r['month_end_max_drawdown'],0)
    def test_fee_monotonic_zero_returns(self):
        rows=[{'month':'2025-01','returns':{'a':0,'b':0}}]
        self.assertGreater(simulate(rows,W,fee=0)['final_value'],simulate(rows,W,fee=.003)['final_value'])
    def test_gap_in_months(self):
        with self.assertRaises(ValueError):simulate([R[0],{'month':'2025-03','returns':R[1]['returns']}],W)
    def test_bad_weights(self):
        with self.assertRaises(ValueError):simulate(R,{'a':.9,'b':.3})
    def test_no_current_return_in_decision(self):
        a=simulate([R[0]],W,monthly=100,fee=0,policy='gap')
        b=simulate([{'month':'2025-01','returns':{'a':-.2,'b':0}}],W,monthly=100,fee=0,policy='gap')
        self.assertAlmostEqual(a['buy_notional'],b['buy_notional'])
if __name__=='__main__':unittest.main()
