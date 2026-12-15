import datetime as dt, unittest, tempfile, json
from pathlib import Path
from update_market import snapshot, collect_dividends, publish, call
class Frame:
    def __init__(self,rows,fields=None):self.rows=rows;self.columns=fields or (rows[0].keys() if rows else [])
    def __len__(self):return len(self.rows)
    def to_dict(self,mode):return self.rows
class Fake:
    def stock_zh_a_spot_em(self):return Frame([{'代码':f'{i:06d}','名称':f'测试{i}','最新价':10,'市盈率-动态':8,'市净率':1} for i in range(3000)])
    def fund_etf_spot_em(self):return Frame([{'代码':f'{510000+i:06d}','名称':f'测试ETF{i}','最新价':1} for i in range(200)])
    def stock_fhps_em(self,date):
        y=int(date[:4]);md=date[4:];rows=[{'代码':f'{i:06d}','方案进度':'实施分配' if i!=1 else '预案','现金分红-现金分红比例':1 if i!=2 else 0,'除权除息日':f'{y+1}-06-01' if i!=3 else '2099-01-01'} for i in range(100)] if md=='1231' else [{'代码':'000004','方案进度':'实施分配','现金分红-现金分红比例':2,'除权除息日':f'{y}-08-01'}] if md=='0630' else []
        if md=='0630':rows+=rows[:]
        return Frame(rows,['代码','方案进度','现金分红-现金分红比例','除权除息日'])
    def stock_yjbb_em(self,date):return Frame([{'股票代码':f'{i:06d}','净利润-净利润':100 if i!=5 else None,'净资产收益率':10,'每股经营现金流量':1,'所处行业':'银行' if i==6 else '制造','最新公告日期':f'{int(date[:4])+1}-04-01'} for i in range(3000)])
    def stock_zcfz_em(self,date):return Frame([{'股票代码':f'{i:06d}','资产-总资产':100,'负债-总负债':50,'公告日期':f'{int(date[:4])+1}-04-01'} for i in range(3000)])
class Tests(unittest.TestCase):
    def test_snapshot(self):
        d=snapshot(Fake(),dt.date(2026,12,15),5,0);self.assertEqual(len(d['rows']),3200);self.assertEqual(d['rows'][0]['dividend_years'],list(range(2021,2026)));self.assertEqual(len(d['rows'][4]['dividend_events']),10);self.assertEqual(d['rows'][1]['dividend_years'],[]);self.assertEqual(d['rows'][2]['dividend_years'],[]);self.assertEqual(d['rows'][3]['dividend_years'],[]);self.assertEqual(d['rows'][-1]['financial'],[]);self.assertEqual(d['rows'][0]['debt_ratio'],50);self.assertIsNone(d['rows'][5]['financial'][0]['profit']);self.assertEqual(len(d['covered_periods']),20)
    def test_bad_response(self):
        a=Fake();a.stock_zh_a_spot_em=lambda:Frame([])
        with self.assertRaises(ValueError):snapshot(a,dt.date(2026,12,15),5,0)
    def test_conflicting_dividends(self):
        a=Fake();orig=a.stock_fhps_em
        def bad(date):
            f=orig(date)
            if date.endswith('0630'):f.rows[-1]=dict(f.rows[-1],**{'现金分红-现金分红比例':9})
            return f
        a.stock_fhps_em=bad
        with self.assertRaises(ValueError):collect_dividends(a,dt.date(2026,12,15),[2025],0)
    def test_empty_schema(self):
        a=Fake();a.stock_fhps_em=lambda date:Frame([])
        with self.assertRaises(ValueError):collect_dividends(a,dt.date(2026,12,15),[2025],0)
    def test_early_year(self):self.assertEqual(snapshot(Fake(),dt.date(2026,3,1),5,0)['financial_year'],2024)
    def test_rate_limit_no_retry(self):
        class Push2RateLimitError(Exception): pass
        attempts=[]
        def blocked():
            attempts.append(1)
            raise Push2RateLimitError('provider throttle')
        with self.assertRaises(Push2RateLimitError):call(blocked)
        self.assertEqual(len(attempts),1)
    def test_preserve_old(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'market.json';old={'mode':'live','fetched_date':'2026-12-01','rows':[{}]*100};publish(p,old);before=p.read_bytes()
            for new in [dict(old,mode='fixture'),dict(old,rows=[{}]),dict(old,fetched_date='2026-11-01')]:
                with self.assertRaises(ValueError):publish(p,new)
                self.assertEqual(p.read_bytes(),before)
if __name__=='__main__':unittest.main()
