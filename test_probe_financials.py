import datetime as dt, unittest
from probe_financials import dividend_rows, annual_row
ASOF=dt.date(2026,12,15)
C='sh.600900'
def dividend(**kw):return dict({'code':C,'dividPayDate':'2025-07-01','dividOperateDate':'2025-07-01','dividCashPsBeforeTax':'0.8'},**kw)
def financial(**kw):return dict({'code':C,'statDate':'2025-12-31','pubDate':'2026-04-01','roeAvg':'0.1'},**kw)
class Tests(unittest.TestCase):
    def test_cash_per_share(self):self.assertEqual(dividend_rows([dividend()],C,2025,ASOF)[0]['cash_per_share_before_tax'],.8)
    def test_missing_payment_not_confirmed(self):self.assertEqual(dividend_rows([dividend(dividPayDate='')],C,2025,ASOF),[])
    def test_payment_year_boundary(self):self.assertEqual(dividend_rows([dividend(dividPayDate='2026-01-01')],C,2025,ASOF),[])
    def test_exact_duplicate(self):self.assertEqual(len(dividend_rows([dividend(),dividend()],C,2025,ASOF)),1)
    def test_conflicting_duplicate(self):
        with self.assertRaises(ValueError):dividend_rows([dividend(),dividend(dividCashPsBeforeTax='0.9')],C,2025,ASOF)
    def test_future_announcement(self):self.assertIsNone(annual_row([financial(pubDate='2027-01-01')],C,2025,ASOF,['roeAvg']))
    def test_missing_financial_value(self):self.assertIsNone(annual_row([financial(roeAvg='')],C,2025,ASOF,['roeAvg'])['values']['roeAvg'])
    def test_report_mismatch(self):
        with self.assertRaises(ValueError):annual_row([financial(statDate='2025-09-30')],C,2025,ASOF,['roeAvg'])
    def test_latest_revision(self):
        r=annual_row([financial(),financial(pubDate='2026-05-01',roeAvg='0.11')],C,2025,ASOF,['roeAvg'])
        self.assertEqual(r['values']['roeAvg'],.11)
if __name__=='__main__':unittest.main()
