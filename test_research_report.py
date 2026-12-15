import unittest
from copy import deepcopy
from research_report import report

V={'status':'research_probe_only','source':'BaoStock fixture','rows':[{'code':'sh.601398','date':'2026-11-30','pe_ttm':8,'pb_mrq':.8,'pe_ttm_percentile':1,'pb_mrq_percentile':1}]}
YEARS=[2023,2024,2025]
def fdata():
    f={'code':'sh.601398','financials':[],'dividends':[]}
    for y in YEARS:
        def r(v):return {'pub_date':f'{y+1}-04-01','stat_date':f'{y}-12-31','values':v}
        f['financials'].append({'year':y,'profit':r({'netProfit':1,'roeAvg':.1,'epsTTM':1}),'balance':r({'liabilityToAsset':.9}),'cashflow':r({'CFOToOR':.1})})
        f['dividends'].append({'operate_year':y,'same_year_paid_events':[{'pay_date':f'{y}-07-01','ex_date':f'{y}-07-01','cash_per_share_before_tax':.3}]})
    return {'status':'probe_only','source':'BaoStock','fetched_date':'2026-12-15','report_years':YEARS,'rows':[f]}
class Tests(unittest.TestCase):
    def test_valuation_only(self):
        r=report(V);self.assertEqual(r['valuation_observed_count'],1);self.assertEqual(r['financial_observed_count'],0);self.assertEqual(r['eligible_for_scoring'],0);self.assertIsNone(r['rows'][0]['score'])
    def test_combined(self):
        r=report(V,fdata());self.assertEqual(r['financial_observed_count'],1);self.assertEqual(r['rows'][0]['observed_cash_events'],3);self.assertEqual(r['eligible_for_scoring'],0)
    def test_missing_not_zero(self):
        f=fdata();f['rows'][0]['dividends']=[];f['rows'][0]['financials'][0]['profit']=None
        r=report(V,f);self.assertFalse(r['rows'][0]['financial_observed']);self.assertFalse(r['rows'][0]['dividend_observed']);self.assertIsNone(r['rows'][0]['score'])
    def test_duplicate_code(self):
        v=deepcopy(V);v['rows']*=2
        with self.assertRaises(ValueError):report(v)
    def test_future_announcement(self):
        f=fdata();f['rows'][0]['financials'][0]['profit']['pub_date']='2027-01-01'
        with self.assertRaises(ValueError):report(V,f)
    def test_duplicate_event(self):
        f=fdata();f['rows'][0]['dividends'][0]['same_year_paid_events']*=2
        with self.assertRaises(ValueError):report(V,f)
    def test_unresolved_group(self):
        f=fdata();g=f['rows'][0]['dividends'][0];g['issue']='duplicate conflict';g['same_year_paid_events']=[]
        result=report(V,f)['rows'][0]
        self.assertEqual(result['observed_cash_events'],2)
        self.assertIn('分红事件冲突：2023',result['missing'])
        self.assertIsNone(result['score'])
    def test_unverified_rank(self):
        v=deepcopy(V);v['rows'][0]['pe_ttm_percentile']=None
        self.assertEqual(report(v)['valuation_observed_count'],0)
if __name__=='__main__':unittest.main()
