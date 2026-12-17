"""Synthetic five-symbol case for evidence coverage, not real financial figures."""
from copy import deepcopy
from datetime import date, timedelta
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from research_report import report
from test_research_report import fdata, V

ROOT = Path(__file__).resolve().parent


class PointInTimeEvidence(unittest.TestCase):
    def test_financials_and_cash_join_at_valuation_cutoff(self):
        f, v = fdata(), deepcopy(V)
        v["rows"][0]["date"] = "2026-02-04"
        f["rows"][0]["financials"][-1]["profit"]["values"]["netProfit"] = -7
        row = report(v, f)["rows"][0]
        self.assertEqual(row["evidence"]["cutoff"], "2026-02-04")
        self.assertEqual(row["financial_years"], [2023, 2024])
        self.assertEqual(row["positive_profit_years"], [2023, 2024])
        self.assertEqual(row["evidence"]["profitability"]["publication_not_before_cutoff_years"], [2025])
        self.assertEqual(row["evidence"]["profitability"]["missing_years"], [2025])
        self.assertEqual(row["evidence"]["profitability"]["nonpositive_years"], [])
        self.assertIn("财报在截点同日或之后，未计入（无时间戳）", row["missing"])

    def test_explicit_earlier_cutoff_filters_cash_and_future_valuation(self):
        f, v = fdata(), deepcopy(V)
        row = report(v, f, as_of="2025-05-01")["rows"][0]
        self.assertEqual(row["evidence"]["years_considered"], [2022, 2023, 2024])
        self.assertEqual(row["evidence"]["dividend_continuity"]["excluded_not_before_cutoff_count"], 1)
        self.assertEqual(row["observed_cash_events"], 2)
        self.assertEqual(row["evidence"]["dividend_continuity"]["missing_payment_years"], [2022])
        self.assertFalse(row["valuation_observed"])
        self.assertEqual(set(row["evidence"]["valuation"].values()), {"after_cutoff"})

    def test_same_day_unordered_publication_and_payment_are_withheld(self):
        f, v = fdata(), deepcopy(V)
        v["rows"][0]["date"] = "2026-04-01"
        r = report(v, f)["rows"][0]
        self.assertEqual(r["financial_years"], [2023, 2024])
        self.assertEqual(r["evidence"]["profitability"]["publication_not_before_cutoff_years"], [2025])
        payment = report(v, f, as_of="2025-07-01")["rows"][0]["evidence"]["dividend_continuity"]
        self.assertEqual(payment["excluded_not_before_cutoff_count"], 1)

    def test_loss_zero_and_missing_are_not_collapsed(self):
        f = fdata()
        records = f["rows"][0]["financials"]
        records[0]["profit"]["values"]["netProfit"] = -2
        records[1]["profit"]["values"]["netProfit"] = 0
        records[2]["profit"]["values"]["netProfit"] = None
        evidence = report(V, f)["rows"][0]["evidence"]["profitability"]
        self.assertEqual(evidence["nonpositive_years"], [2023, 2024])
        self.assertEqual(evidence["missing_years"], [2025])
        self.assertEqual(evidence["growth_status"], "nonpositive_profit_not_growth_comparable")
        self.assertNotIn("growth_rate", evidence)

    def test_special_cash_and_unknown_never_confirm_continuity(self):
        f = fdata()
        f["rows"][0]["dividends"][0]["same_year_paid_events"][0]["distribution_kind"] = "special"
        f["rows"][0]["dividends"][1]["same_year_paid_events"][0]["distribution_kind"] = "regular"
        evidence = report(V, f)["rows"][0]["evidence"]["dividend_continuity"]
        self.assertEqual(evidence["observed_payment_years"], [2023, 2024, 2025])
        self.assertEqual(evidence["unclassified_event_count"], 2)
        self.assertEqual(evidence["special_labeled_years"], [2023])
        self.assertEqual(evidence["regular_continuity"], "not_verified")

    def test_both_ratios_report_evidence_separately(self):
        v = deepcopy(V)
        v["rows"][0].update(pe_ttm=-0.1, pb_mrq_percentile=None)
        r = report(v)["rows"][0]
        self.assertEqual(set(r["evidence"]["valuation"].values()),
                         {"nonpositive_not_comparable", "ratio_observed_history_pending"})
        self.assertFalse(r["valuation_observed"])
        self.assertIsNone(r["score"])

    def test_cash_ratio_not_free_cash_flow_and_bank_has_own_gap(self):
        r = report(V, fdata())["rows"][0]["evidence"]["financial_stability"]
        self.assertEqual(r["operating_cash_ratio_observed_years"], [2023, 2024, 2025])
        self.assertEqual(r["free_cash_flow"], "missing_cash_amount_and_capital_expenditure")
        self.assertEqual(r["bank_regulatory_check"], "required_missing")
        self.assertEqual(r["conclusion"], "pending_independent_review")

    def test_invalid_cutoffs_or_payment_rows_fail_closed(self):
        for invalid in ((date.today()+timedelta(days=2)).isoformat(), "20261130", "2026-02-30"):
            with self.subTest(cutoff=invalid), self.assertRaises(ValueError):
                report(V, fdata(), as_of=invalid)
        f = fdata()
        f["rows"][0]["dividends"][0]["same_year_paid_events"][0]["ex_date"] = "2023-07-02"
        with self.assertRaises(ValueError):
            report(V, f)

    def test_empty_year_probe_is_not_no_dividends(self):
        f = fdata()
        f["rows"][0]["dividends"][2]["same_year_paid_events"] = []
        r = report(V, f)["rows"][0]["evidence"]["dividend_continuity"]
        self.assertEqual(r["missing_payment_years"], [2025])
        self.assertEqual(r["regular_continuity"], "not_verified")

    def test_entry_point_five_synthetic_samples_no_ranking_or_new_symbols(self):
        # Mirror the existing acceptance sample scope; all input amounts below are synthetic fixtures.
        symbols = ["sh.600900", "sh.601398", "sh.600036", "sz.000333", "sh.600941"]
        f = fdata()
        financial = []
        for symbol in ("sh.600900", "sh.601398", "sz.000333"):
            values = deepcopy(f["rows"][0])
            values["code"] = symbol
            financial.append(values)
        v = deepcopy(V)
        v["rows"] = [dict(V["rows"][0], code=code) for code in symbols]
        f["rows"] = financial
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            val, fin, out = [folder / filename for filename in ("v.json", "f.json", "result.json")]
            val.write_text(json.dumps(v))
            fin.write_text(json.dumps(f))
            result = subprocess.run([sys.executable, "-B", str(ROOT/"research_report.py"), str(val),
                                     "--financial", str(fin), "--as-of", "2026-11-30", "--out", str(out)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(out.read_text())
            self.assertEqual(data, json.loads(result.stdout))
        self.assertEqual(data["sample_count"], 5)
        self.assertEqual(data["financial_observed_count"], 3)
        self.assertEqual(data["eligible_for_scoring"], 0)
        by_code = {r["code"]: r for r in data["rows"]}
        self.assertEqual(set(by_code), set(symbols))
        self.assertTrue(all(row["score"] is None and row["status"] == "待核查" for row in by_code.values()))
        self.assertEqual(by_code["sh.600036"]["evidence"]["profitability"]["missing_years"], [2023, 2024, 2025])
        self.assertEqual(by_code["sh.600036"]["evidence"]["financial_stability"]["bank_regulatory_check"], "required_missing")
