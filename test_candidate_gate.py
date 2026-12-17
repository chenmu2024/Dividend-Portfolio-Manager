import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from candidate_gate import gate


def e(basis, value, as_of="2026-11-30", published_on="2026-11-30", **extra):
    return dict(basis=basis,value=value,as_of=as_of,published_on=published_on,
                source_url="https://example.invalid/synthetic-only",verification="verified",**extra)


def fixture(kind="etf"):
    code, as_of = "000000", "2026-12-01"  # Synthetic, not a real input.
    c = dict(code=code,type=kind,
       quote=e("exchange_close_cny_per_share","10"),
       dividend=e("gross_cash_paid_per_share_trailing_12m","0.5",start="2025-12-01",end="2026-11-30",
                  coverage_complete=True,only_implemented=True,same_share_basis=True,share_basis_as_of="2026-11-30"))
    p = dict(max_quote_age_days=3,max_dividend_age_days=31,min_cash_paid_cny_per_share="0.01",
             target_history_cash_yield="0.05")
    if kind=="etf":
        c["etf_scale"]=e("fund_net_assets_cny","50000000","2026-09-30","2026-10-28")
        p.update(max_etf_scale_age_days=100,min_etf_scale_cny="1000000")
    else:
        c["industry"]="non_financial"
        c["valuation"]=e("pe_ttm","12")
        c["financials"]=e("consolidated_audited_annual",None,"2025-12-31","2026-04-02",
                          net_profit_cny="1500",operating_cash_flow_cny="1400",liabilities_to_assets="0.5")
        p.update(valuation_method="pe_ttm",max_valuation_multiple="15",max_valuation_age_days=3,
                 max_financial_age_days=450,max_liabilities_to_assets="0.7")
    return dict(schema="candidate-gate/v1",fixture_only=True,as_of=as_of,candidate=c,policy=p)


class CandidateGateTests(unittest.TestCase):
    def test_etf_plus_boundary_real_cli(self):
        d=fixture()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp,"input.json")
            p.write_text(json.dumps(d),encoding="utf-8")
            actual=subprocess.run([sys.executable,"-B","candidate_gate.py",str(p)],text=True,capture_output=True,check=True)
        data=json.loads(actual.stdout)
        self.assertEqual(data["result"],"条件满足")
        self.assertEqual(data["mode"],"synthetic_fixture")
        self.assertEqual(data["price_session"]["status"],"not_provided")
        self.assertFalse(data["price_session"]["daily_review_eligible"])
        rows={r["rule"]:r for r in data["rules"]}
        self.assertNotIn("stock_valuation",rows)
        self.assertEqual(rows["historical_cash_yield_reference"]["max_reference_price_cny"],"10.0000")

    def test_exact_no_round_up(self):
        d=fixture()
        d["candidate"]["quote"]["value"]="10.0001"
        self.assertEqual(gate(d)["result"],"观察")

    def test_all_no_false_positives(self):
        changes=(
            ("stale price",("quote","as_of"),"2026-11-22"),
            ("future release",("dividend","published_on"),"2026-12-02"),
            ("YTD not 12mo",("dividend","start"),"2026-01-01"),
            ("not all distributions",("dividend","coverage_complete"),False),
            ("announced-only",("dividend","only_implemented"),False),
            ("fallback for corporate action",("dividend","same_share_basis"),False),
            ("different basis date",("dividend","share_basis_as_of"),"2026-11-29"),
            ("daily NAV not close",("quote","basis"),"official_nav_cny"),
            ("unknown verification",("quote","verification"),"pending"),
            ("source omitted",("quote","source_url"),""),
            ("impossible date",("quote","published_on"),"2026-11-31"),
            ("zero closing price",("quote","value"),"0"),
            ("malformed price",("quote","value"),True),
        )
        for name,(field,k),v in changes:
            with self.subTest(name=name):
                d=fixture()
                d["candidate"][field][k]=v
                self.assertEqual(gate(d)["result"],"资料不足")

    def test_stale_quote_cannot_be_overridden_with_extreme_limit(self):
        d=fixture()
        d['policy']['max_quote_age_days']=1000
        self.assertEqual(gate(d)['result'],'资料不足')

    def test_exact_session_across_weekend(self):
        d=fixture()
        d["candidate"]["quote"]=e("exchange_close_cny_per_share","10","2026-12-04","2026-12-04")
        d["candidate"]["dividend"]["share_basis_as_of"]="2026-12-04"
        d.update(as_of="2026-12-07",strict_price_session=True,expected_price_session="2026-12-07")
        res=gate(d)
        self.assertEqual(res["result"],"资料不足")
        self.assertEqual(res["price_session"]["status"],"mismatch")
        self.assertEqual(res["price_session"]["quote_observed"],"2026-12-04")
        self.assertTrue(all("max_reference_price_cny" not in x for x in res["rules"]))
        # On Saturday, caller supplies Friday as the last close, rather than Saturday.
        d.update(as_of="2026-12-05",expected_price_session="2026-12-04")
        res=gate(d)
        self.assertEqual(res["result"],"条件满足")
        self.assertEqual(res["price_session"]["status"],"matched")
        self.assertFalse(res["price_session"]["daily_review_eligible"])  # Still a fixture.

    def test_strict_requires_expected_and_rejects_future_or_malformed(self):
        for expected,status in [(None,"missing_for_strict"),("2026-12-02","invalid_expected"),("Dec 1","invalid_expected")]:
            with self.subTest(expected=expected):
                d=fixture()
                d.update(strict_price_session=True,expected_price_session=expected)
                res=gate(d)
                self.assertEqual(res["result"],"资料不足")
                self.assertEqual(res["price_session"]["status"],status)
                self.assertFalse(res["price_session"]["daily_review_eligible"])

    def test_supplied_session_aligns_even_outside_strict_mode(self):
        d=fixture()
        d["expected_price_session"]="2026-11-27"
        self.assertEqual(gate(d)["price_session"]["status"],"mismatch")
        self.assertEqual(gate(d)["result"],"资料不足")
        d["expected_price_session"]="2026-11-30"
        res=gate(d)
        self.assertEqual(res["price_session"]["status"],"matched")
        self.assertFalse(res["price_session"]["daily_review_eligible"])

    def test_forbid_valuation_etf(self):
        d=fixture()
        d["policy"]["valuation_method"]="pe_ttm"
        self.assertEqual(gate(d)["result"],"资料不足")

    def test_stock_divergent_cases(self):
        d=fixture("stock")
        self.assertEqual(gate(d)["result"],"条件满足")
        bad=copy.deepcopy(d)
        bad["candidate"]["financials"]["operating_cash_flow_cny"]="-5"
        self.assertEqual(gate(bad)["result"],"观察")
        bad["candidate"]["valuation"]["value"]="0"
        self.assertEqual(gate(bad)["result"],"资料不足")
        bad=copy.deepcopy(d)
        bad["candidate"]["valuation"]["as_of"]="2026-11-29"
        self.assertEqual(gate(bad)["result"],"资料不足")

    def test_bank_uses_own_safeguards(self):
        d=fixture("stock")
        d["candidate"].update(industry="bank",valuation=e("pb_latest_report","0.9"))
        d["candidate"]["financials"]=e("consolidated_audited_annual",None,"2025-12-31","2026-04-02",
                                       cet1_ratio="0.13",npl_ratio="0.015")
        d["policy"].update(valuation_method="pb_latest_report",max_valuation_multiple="1.5",min_cet1_ratio="0.1",max_npl_ratio="0.02")
        self.assertEqual(gate(d)["result"],"条件满足")
        d["candidate"]["financials"]["npl_ratio"]="0.025"
        self.assertEqual(gate(d)["result"],"观察")
        d["policy"]["valuation_method"]="pe_ttm"
        self.assertEqual(gate(d)["result"],"资料不足")

    def test_not_recommendation_when_policy_missing(self):
        d=fixture()
        d["policy"]={}
        self.assertEqual(gate(d)["result"],"资料不足")

    def test_proven_zero_vs_unknown(self):
        d=fixture()
        d["candidate"]["dividend"]["value"]="0"
        self.assertEqual(gate(d)["result"],"观察")
        d["candidate"]["dividend"]["value"]=None
        self.assertEqual(gate(d)["result"],"资料不足")

    def test_historical_model_remains_disabled(self):
        d=fixture("stock")
        d["policy"]["historical_percentile_model"]=True
        self.assertEqual(gate(d)["result"],"资料不足")

    def test_invalid_document_and_dup_no_results(self):
        for text in ['{"schema": "wrong"}','{"schema": "candidate-gate/v1", "schema": "candidate-gate/v1"}','{"value": NaN}']:
            with self.subTest(text=text), tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp,"input.json")
                p.write_text(text,encoding="utf-8")
                x=subprocess.run([sys.executable,"-B","candidate_gate.py",str(p)],text=True,capture_output=True)
                self.assertEqual(x.returncode,2)
                self.assertEqual(x.stdout,"")


if __name__=="__main__":
    unittest.main()
