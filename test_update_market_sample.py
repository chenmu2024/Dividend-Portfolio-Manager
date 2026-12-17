"""Synthetic probe fixtures only: no network, no personal data, no zero-filled evidence."""
import copy
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import research_universe as universe
import update_market_sample as sample
from update_market_sample import publish_sample as publish

DAY = dt.date(2026, 12, 17)
BAO_SYMBOLS = ["sh.600900", "sh.601398", "sh.600036", "sz.000333", "sh.600941"]


def monthly(count=24):
    return [{"date": f"{2024 + i // 12}-{(i % 12) + 1:02d}-28", "price": 10.0,
             "pe_ttm": 8.0, "pb_mrq": 1.2} for i in range(count)]


def etf_probe(rows=None):
    rows = rows if rows is not None else [
        {"kind": "etf", "market": None, "code": "510300", "name": "沪深300ETF", "price": 4.12},
        {"kind": "etf", "market": None, "code": "512890", "name": "红利低波ETF", "price": 1.05},
    ]
    return {"status": "probe_only", "source": "AKShare/Sina", "fetched_date": DAY.isoformat(),
            "quote_date_verified": False, "scope": "etf", "rows": rows, "missing": []}


def bao_probe(rows=None):
    rows = rows if rows is not None else [{"code": c, "monthly": monthly()} for c in BAO_SYMBOLS]
    return {"status": "probe_only", "source": "BaoStock unadjusted close, peTTM, pbMRQ",
            "fetched_date": DAY.isoformat(), "scope": "five research stocks only", "rows": rows}


def stock_probe(rows=None):
    rows = rows if rows is not None else [
        {"kind": "stock", "market": "sh", "code": "600900", "name": "长江电力", "price": 28.15},
        {"kind": "stock", "market": "sh", "code": "601398", "name": "工商银行", "price": 6.42},
        {"kind": "stock", "market": "sz", "code": "000651", "name": "格力电器", "price": None},
    ]
    return {"status": "probe_only", "source": "AKShare/Sina getHQNodeDataSimple (hs_a)",
            "fetched_date": DAY.isoformat(), "quote_date_verified": False, "scope": "stock",
            "rows": rows, "missing": []}


class SampleSnapshot(unittest.TestCase):
    def setUp(self):
        self.data = sample.build(etf_probe(), bao_probe(), DAY, universe.load())

    def test_schema_one_shape(self):
        self.assertEqual(self.data["schema"], 1)
        self.assertEqual(self.data["mode"], "sample")
        self.assertEqual(self.data["fetched_date"], "2026-12-17")
        self.assertEqual(len(self.data["report_years"]), 10)
        self.assertEqual(max(self.data["report_years"]), 2025)
        self.assertEqual(len(self.data["rows"]), 5)
        self.assertIn("小样本通道", self.data["source"])

    def test_no_zero_filled_evidence(self):
        for r in self.data["rows"]:
            self.assertEqual(r["annual_years"], [])
            self.assertEqual(r["dividend_years"], [])
            self.assertIsNone(r["pe"])
            self.assertIsNone(r["pb"])
        stocks = [r for r in self.data["rows"] if r["kind"] == "stock"]
        self.assertEqual({r["code"] for r in stocks}, {"600900", "601398", "600941"})
        self.assertTrue(all(r["price"] is None for r in stocks))
        etfs = [r for r in self.data["rows"] if r["kind"] == "etf"]
        self.assertEqual({r["name"] for r in etfs}, {"沪深300ETF", "红利低波ETF"})

    def test_coverage_declares_gaps(self):
        c = self.data["coverage"]
        self.assertEqual(c["status"], "sample_channel_only")
        self.assertEqual(c["etf_quotes"]["rows"], 2)
        self.assertEqual(c["stock_valuation"]["symbols"], 5)
        self.assertEqual(c["stock_valuation"]["inside_universe"], 3)
        self.assertEqual(set(c["stock_valuation"]["outside_universe"]), {"600036", "000333"})
        self.assertTrue(c["stock_valuation"]["not_current_quotes"])
        self.assertTrue(any("A 股当日行情" in x for x in c["missing"]))
        self.assertFalse(c["etf_quotes"]["quote_date_verified"])

    def test_limit_caps_etf_rows(self):
        d = sample.build(etf_probe(), bao_probe(), DAY, universe.load(), limit=1)
        self.assertEqual(sum(r["kind"] == "etf" for r in d["rows"]), 1)

    def test_read_probe_rejects_non_probe_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "p.json"
            bad = etf_probe()
            bad["status"] = "production"
            p.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                sample.read_probe(p, "etf", "AKShare/Sina")

    def test_build_rejects_wrong_scope(self):
        bad = copy.deepcopy(bao_probe())
        bad["scope"] = "etf"
        with self.assertRaises(ValueError):
            sample.build(etf_probe(), bad, DAY, universe.load())

    def test_build_rejects_bad_etf_row(self):
        rows = etf_probe()["rows"]
        for mutate in (lambda r: r.update(code="51030"),
                       lambda r: r.update(price=-1),
                       lambda r: r.update(name="")):
            with self.subTest(mutate=mutate):
                bad = copy.deepcopy(rows)
                mutate(bad[0])
                with self.assertRaises(ValueError):
                    sample.build(etf_probe(bad), bao_probe(), DAY, universe.load())

    def test_build_rejects_short_bao_history(self):
        bad = bao_probe([{"code": c, "monthly": monthly(3)} for c in BAO_SYMBOLS])
        with self.assertRaises(ValueError):
            sample.build(etf_probe(), bad, DAY, universe.load())

    def test_stock_probe_adds_real_quotes_without_filling_gaps(self):
        d = sample.build(etf_probe(), bao_probe(), DAY, universe.load(), stock_probe=stock_probe())
        stocks = {r["code"]: r for r in d["rows"] if r["kind"] == "stock"}
        self.assertEqual(set(stocks), {"600900", "601398", "000651", "600941"})
        self.assertEqual(stocks["600900"]["price"], 28.15)
        self.assertIsNone(stocks["000651"]["price"])
        self.assertIsNone(stocks["600941"]["price"])
        self.assertTrue(all(r["pe"] is None and r["pb"] is None and r["annual_years"] == [] for r in stocks.values()))
        c = d["coverage"]
        self.assertEqual(c["stock_quotes"]["rows"], 3)
        self.assertEqual(c["stock_quotes"]["with_price"], 2)
        self.assertEqual(c["stock_quotes"]["request_limit"], 5000)
        self.assertEqual(set(c["stock_valuation"]["universe_stocks_with_quote"]), {"600900", "601398"})
        self.assertFalse(any("A 股当日行情" in x for x in c["missing"]))
        self.assertTrue(any("jsonp" in x for x in c["channel_notes"]))
        self.assertEqual(c["etf_quotes"]["rows"], 2)

    def test_build_rejects_wrong_stock_probe_scope(self):
        bad = stock_probe()
        bad["scope"] = "etf"
        with self.assertRaises(ValueError):
            sample.build(etf_probe(), bao_probe(), DAY, universe.load(), stock_probe=bad)

    def test_build_rejects_bad_stock_row(self):
        bad = stock_probe()
        bad["rows"][0]["price"] = 0
        with self.assertRaises(ValueError):
            sample.build(etf_probe(), bao_probe(), DAY, universe.load(), stock_probe=bad)
        bad = stock_probe()
        bad["rows"][0]["code"] = "60090"
        with self.assertRaises(ValueError):
            sample.build(etf_probe(), bao_probe(), DAY, universe.load(), stock_probe=bad)

    def test_publish_refuses_sharply_reduced_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "market-sample.json"
            publish(p, self.data)
            small = sample.build(etf_probe(), bao_probe(), DAY, universe.load(), limit=1)
            with self.assertRaises(ValueError):
                publish(p, small)
            self.assertEqual(len(json.loads(p.read_text(encoding="utf-8"))["rows"]), 5)


if __name__ == "__main__":
    unittest.main()
