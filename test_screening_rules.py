"""Synthetic evidence fixtures only: three states, no ranking, no buy signals."""
import datetime as dt
import unittest

import research_universe as universe
import screening_rules as rules

DAY = dt.date(2026, 12, 17)


def market(rows=None):
    rows = rows if rows is not None else [
        {"kind": "stock", "code": "600900", "name": "长江电力", "price": 28.0},
        {"kind": "stock", "code": "601398", "name": "工商银行", "price": 6.4},
        {"kind": "etf", "code": "512890", "name": "华泰柏瑞红利低波ETF", "price": 1.05},
    ]
    return {"schema": 1, "mode": "live", "fetched_date": DAY.isoformat(),
            "report_years": list(range(2016, 2026)), "rows": rows}


def bao_probe():
    monthly = [{"date": f"{2023 + i // 12}-{(i % 12) + 1:02d}-28", "price": 10.0 + i * .1,
                "pe_ttm": 8.0 + i * .1, "pb_mrq": 1.0 + i * .01} for i in range(36)]
    return {"status": "probe_only", "source": "BaoStock unadjusted close, peTTM, pbMRQ",
            "fetched_date": DAY.isoformat(), "scope": "five research stocks only",
            "rows": [{"code": "sh.600900", "monthly": monthly}]}


def full_evidence():
    return {"stocks": {"600900": {
        "dividend_years": list(range(2016, 2026)), "dps": 1.0, "payout_ratio": .6,
        "profit_positive": True, "ocf_positive": True, "fcf_covers_dividend": True,
        "industry_leader": True, "business_simple": True, "debt_ok": True}}}


class ThreeState(unittest.TestCase):
    def test_board_shape_and_all_unknown_without_evidence(self):
        d = rules.build(universe.load(), market(), bao_probe(), day=DAY)
        self.assertEqual(d["schema"], "dpm-screening-board/1")
        self.assertEqual(d["status"], "research_only")
        self.assertEqual(len(d["rows"]), 19)
        self.assertEqual(len(d["rule_table"]), 12)
        self.assertEqual(d["summary"], {"通过": 0, "未通过": 0, "待核": 19})
        self.assertIn("不是买入名单", d["disclaimer"])
        self.assertEqual([r["code"] for r in d["rows"]],
                         [r["code"] for r in universe.load()["stocks"] + universe.load()["etfs"]])

    def test_valuation_board_is_computed_against_prior_observations(self):
        board = rules.valuation_board(bao_probe())
        self.assertEqual(len(board), 2)
        pe = [b for b in board if b["metric"] == "pe"][0]
        self.assertEqual(pe["status"], "computed")
        self.assertEqual(pe["valid"], 35)
        self.assertIsNotNone(pe["percentile"])
        self.assertIn("不是买入信号", pe["reason"])

    def test_etf_does_not_inherit_stock_rules(self):
        d = rules.build(universe.load(), market(), bao_probe(), day=DAY)
        etf = [r for r in d["rows"] if r["kind"] == "etf"][0]
        self.assertEqual(etf["status"], "待核")
        self.assertEqual(len(etf["rules"]), 1)
        self.assertIsNone(etf["valuation_percentile"])

    def test_unverified_scalar_evidence_never_reaches_final_pass(self):
        r = rules.check("600900", "长江电力", "水电", 28.0, full_evidence()["stocks"], {"600900": 0.2}, "stock", DAY)
        self.assertEqual(r["status"], "待核")
        self.assertTrue(any(x["rule"] == "独立证据核验" for x in r["rules"]))

    def test_high_yield_triggers_rejection_not_recommendation(self):
        e = {"600900": {"dps": 3.0}}
        r = rules.check("600900", "长江电力", "水电", 28.0, e, {}, "stock")
        self.assertEqual(r["status"], "未通过")
        self.assertIn("强审查", " ".join(x["reason"] for x in r["rules"]))

    def test_st_name_is_rejected(self):
        r = rules.check("600900", "ST长江", "水电", 28.0, {}, {}, "stock")
        self.assertEqual(r["status"], "未通过")
        self.assertEqual([x for x in r["rules"] if x["rule"] == "st_name"][0]["status"], "未通过")

    def test_financial_sector_gets_manual_review(self):
        e = {"601398": {"fcf_covers_dividend": True, "debt_ok": True}}
        r = rules.check("601398", "工商银行", "银行", 6.4, e, {}, "stock")
        for name in ("自由现金流", "财务风险"):
            self.assertEqual([x for x in r["rules"] if x["rule"] == name][0]["status"], "待核")

    def test_missing_price_never_becomes_zero_yield(self):
        r = rules.check("600900", "长江电力", "水电", None, {"600900": {"dps": 1.0}}, {}, "stock")
        self.assertEqual([x for x in r["rules"] if x["rule"] == "股息率"][0]["status"], "待核")

    def test_build_rejects_bad_inputs(self):
        with self.assertRaises(ValueError):
            rules.build({"schema": "wrong"}, market(), day=DAY)
        with self.assertRaises(ValueError):
            rules.build(universe.load(), {"rows": "bad"}, day=DAY)


if __name__ == "__main__":
    unittest.main()
