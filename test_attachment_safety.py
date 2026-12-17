"""Synthetic boundary regression; not market data or buy signals."""
import datetime as dt
import copy
import json
import tempfile
import unittest
from pathlib import Path
from probe_sources import parse_sina_stock_jsonp
import screening_rules as rules
import update_market_sample as sample
from test_screening_rules import full_evidence, bao_probe
from test_update_market_sample import etf_probe, bao_probe as sample_bao

DAY=dt.date(2026,12,17)
U={"stocks":[{"code":"600900","name":"synthetic"},{"code":"601398","name":"synthetic"},{"code":"600941","name":"synthetic"}]}

class Boundary(unittest.TestCase):
    def test_probe_parse(self):
        rows=[{"symbol":f"sh{600000+i:06d}","name":"Fixture","trade":"1.0"} for i in range(3000)]
        payload=lambda r:"callback("+json.dumps(r)+");"
        self.assertEqual(len(parse_sina_stock_jsonp(payload(rows))),3000)
        for invalid in (rows[:-1], [None]+rows[1:], rows[:-1]+[rows[0]]):
            with self.assertRaises(ValueError):
                parse_sina_stock_jsonp(payload(invalid))
        bad=copy.deepcopy(rows);bad[0]["name"]=None
        with self.assertRaises(ValueError):parse_sina_stock_jsonp(payload(bad))
        bad=copy.deepcopy(rows);bad[0]["trade"]=True
        self.assertIsNone(parse_sina_stock_jsonp(payload(bad))[0]["price"])

    def test_non_consecutive_and_false_string(self):
        e=full_evidence()["stocks"]
        e["600900"].update(dividend_years=[2010,2012,2014,2016,2018],profit_positive="false")
        r=rules.check("600900","fixture","水电",28,e,{"600900":.2},"stock",DAY)
        self.assertEqual(r["status"],"待核")
        for key in ("连续现金分红","盈利能力"):
            self.assertEqual(next(x["status"] for x in r["rules"] if x["rule"]==key),"待核")
    def test_malformed_year_and_payout(self):
        e=full_evidence()["stocks"]
        e["600900"].update(dividend_years=123,payout_ratio="0.6")
        r=rules.check("600900","fixture","水电",28,e,{"600900":.2},"stock",DAY)
        self.assertEqual(r["status"],"待核")
    def test_no_verified_pass(self):
        r=rules.check("600900","fixture","水电",28,full_evidence()["stocks"],{"600900":.2},"stock",DAY)
        self.assertEqual(r["status"],"待核")
    def test_future_valuation(self):
        b=bao_probe()
        b["rows"][0]["monthly"][-1]["date"]="2099-12-31"
        self.assertEqual(rules.valuation_board(b,DAY),[])
    def test_stale_and_future_collection(self):
        for d in ("2020-01-01","2027-01-01"):
            p=etf_probe();p["fetched_date"]=d
            with self.assertRaises(ValueError):
                sample.build(p,sample_bao(),DAY,U)
    def test_sample_not_live(self):
        d=sample.build(etf_probe(),sample_bao(),DAY,U)
        self.assertEqual(d["mode"],"sample")
        self.assertFalse(d["quote_date_verified"])
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"market.json"
            p.write_text('{"mode":"live"}')
            with self.assertRaises(ValueError):sample.publish_sample(p,d)
            self.assertEqual(json.loads(p.read_text()),{"mode":"live"})
            p=Path(tmp)/"market-sample.json";sample.publish_sample(p,d)
            self.assertEqual(json.loads(p.read_text())["mode"],"sample")
    def test_bad_quotes(self):
        for v in (True,float("inf"),float("nan"),0):
            p=etf_probe();p["rows"][0]["price"]=v
            with self.assertRaises(ValueError):
                sample.build(p,sample_bao(),DAY,U)

if __name__=="__main__":unittest.main()
