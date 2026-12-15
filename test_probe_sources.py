import unittest
from probe_sources import normalize_sina, bs_rows

class Frame:
    def __init__(self,rows,columns=None):
        self.rows=rows
        self.columns=columns if columns is not None else list(rows[0])
    def to_dict(self,mode):return self.rows

def sample(count=200):
    return [{'symbol':f'sh{510000+i:06d}','name':'Synthetic ETF','trade':1.23} for i in range(count)]

class FakeResult:
    def __init__(self,fields,rows,error='0'):
        self.fields=fields;self.error_code=error;self.error_msg='fixture';self.rows=iter(rows);self.current=None
    def next(self):
        self.current=next(self.rows,None)
        return self.current is not None
    def get_row_data(self):return self.current

class Tests(unittest.TestCase):
    def test_sina_normalizes_prefixed_codes(self):
        out=normalize_sina(Frame(sample()),'etf')
        self.assertEqual(len(out),200)
        self.assertEqual(out[0]['code'],'510000')
        self.assertEqual(out[0]['market'],'sh')
        self.assertEqual(out[0]['price'],1.23)
        self.assertNotIn('pe',out[0])
    def test_missing_prices_not_zero(self):
        rows=sample();rows[0]['trade']='NaN'
        self.assertIsNone(normalize_sina(Frame(rows),'etf')[0]['price'])
    def test_insufficient_coverage(self):
        with self.assertRaises(ValueError):normalize_sina(Frame(sample(199)),'etf')
    def test_duplicate_rejected(self):
        rows=sample();rows[-1]=rows[0]
        with self.assertRaises(ValueError):normalize_sina(Frame(rows),'etf')
    def test_wrong_schema(self):
        with self.assertRaises(ValueError):normalize_sina(Frame([{'unexpected':'x'}]),'etf')
    def test_bao_schema(self):
        r=FakeResult(['date','code'],[['2026-01-01','sh.600900']])
        self.assertEqual(bs_rows(r,['date','code'])[0]['code'],'sh.600900')
    def test_bao_error(self):
        with self.assertRaises(RuntimeError):bs_rows(FakeResult(['code'],[],error='100'),['code'])
    def test_bao_malformed(self):
        with self.assertRaises(ValueError):bs_rows(FakeResult(['date','code'],[['2026-01-01']]),['date','code'])
if __name__=='__main__':unittest.main()
