"""Offline monthly check; new evidence in fixtures is synthetic."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import monthly_official_evidence_check as monthly
import settlement_source_cache as cache
import stage_settlement_announcement as stage
from test_stage_settlement_announcement import MANIFEST, PDF, RAW, SOURCE, TEXT

ROOT = Path(__file__).resolve().parent
TODAY = date(2026, 12, 17)
PIN = next(iter(monthly.PIN))
MONTH = "2026-12"


def receipt(url=SOURCE, title_day="2024-05-22", transport="saved", pdf=PDF, **overrides):
    return {"url": url, "fund": "511010", "published_on": title_day,
            "checked_on": TODAY.isoformat(), "transport": transport,
            "file": "source.pdf" if transport == "saved" else None,
            "sha256": sha256(pdf).hexdigest() if transport == "saved" else None} | overrides


class MonthlyCheck(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.store = self.dir/"accepted"
        self.plan = self.dir/"receipts.json"
        self.file = self.dir/"source.pdf"
        self.file.write_bytes(PDF)
        cache.promote(RAW, MANIFEST, self.store, TODAY)
        self.state = self.store/"official-source-cache.json"
        self.before = self.state.read_bytes()

    def check(self, *entries, **kwargs):
        if entries:
            self.plan.write_text(json.dumps({"schema": monthly.RECEIPTS, "month": MONTH, "entries": entries}))
        options = {"store": self.store, "receipts": self.plan if entries else None, "source_dir": self.dir}
        options.update(kwargs)
        result = monthly.check(MONTH, TODAY, ROOT/"data/official_etf_sources_v1.json",
                               ROOT/"data/official_etf_sources_v1.manifest.json", **options)
        self.assertEqual(self.before, self.state.read_bytes())
        self.assertFalse((self.store/".promote.lock").exists())
        self.assertFalse(result["official_coverage_complete"] or result["publication_performed"])
        self.assertTrue(result["unknown_is_not_zero"])
        self.assertNotIn(str(self.dir), json.dumps(result))
        return result

    @staticmethod
    def row(result, url=SOURCE):
        return next(item for item in result["findings"] if item["url"] == url)

    def test_no_inputs_does_not_claim_any_source_checked(self):
        result = self.check()
        self.assertEqual(result["status"], "manual_source_review_pending")
        self.assertEqual(len(result["findings"]), 8)
        self.assertTrue(all(row["status"] == "no_receipt_not_checked" and row["checked_on"] is None
                            for row in result["findings"]))

    def test_failure_and_no_material_are_two_different_results(self):
        url = "https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-06-22/511010_20260622_0EYP.pdf"
        result = self.check(receipt(transport="download_failed"), receipt(url, "2026-06-22", "no_document_reported"))
        self.assertEqual(self.row(result)["status"], "download_failed")
        self.assertEqual(self.row(result, url)["status"], "no_document_reported")

    def test_new_evidence_and_failed_parse_only_return_review_status(self):
        for text, expected in ((TEXT, "new_evidence_review_required"),
                               (TEXT.replace("8.144", ""), "parse_failed_no_fact")):
            with self.subTest(expected=expected), patch.object(stage, "extract_text", return_value=text):
                row = self.row(self.check(receipt()))
                self.assertEqual(row["status"], expected)
                self.assertNotIn("amount", row)
                self.assertEqual("event_id" in row, expected == "new_evidence_review_required")

    def test_missing_file_and_corrupt_saved_bytes(self):
        self.assertEqual(self.row(self.check(receipt(file="missing.pdf")))["status"], "downloaded_file_missing")
        self.file.write_bytes(b"<html>500</html>")
        self.assertEqual(self.row(self.check(receipt(pdf=b"<html>500</html>")))["status"], "validation_failed")
        self.file.write_bytes(PDF)
        self.assertEqual(self.row(self.check(receipt(sha256="0"*64)))["status"], "validation_failed")

    def test_pinned_source_change_never_reparsed(self):
        with patch.object(stage, "extract_text") as parse:
            row = self.row(self.check(receipt(PIN, "2026-09-15")), PIN)
        parse.assert_not_called()
        self.assertEqual(row["status"], "known_source_bytes_changed_review_required")

    def test_known_terms_remain_no_change(self):
        text = (TEXT.replace("2024 年 5 月 22 日", "2026 年 9 月 15 日")
                .replace("2024 年 5 月 24 日", "2026 年 9 月 17 日")
                .replace("2024 年 5 月 27 日", "2026 年 9 月 18 日")
                .replace("2024 年 5 月 30 日", "2026 年 9 月 23 日").replace("8.144", "6.204"))
        with patch.dict(monthly.PIN, {PIN: sha256(PDF).hexdigest()}), patch.object(stage, "extract_text", return_value=text):
            row = self.row(self.check(receipt(PIN, "2026-09-15")), PIN)
        self.assertEqual((row["status"],row["event_id"]), ("same_record_no_change", "511010-cash-2026-09-18"))

    def test_future_pay_and_outside_cutoff_do_not_enter_existing_research(self):
        url = "https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-12-14/511010_20261214_TEST.pdf"
        text = (TEXT.replace("2024 年 5 月 22 日", "2026 年 12 月 14 日")
                .replace("2024 年 5 月 24 日", "2026 年 12 月 15 日")
                .replace("2024 年 5 月 27 日", "2026 年 12 月 16 日")
                .replace("2024 年 5 月 30 日", "2026 年 12 月 23 日"))
        for altered, expected in ((text, "announced_not_yet_payable_review_required"),
                                  (text.replace("12 月 23 日", "12 月 16 日"), "outside_current_research_window_review_required")):
            with self.subTest(expected=expected), patch.object(stage, "extract_text", return_value=altered):
                self.assertEqual(self.row(self.check(receipt(url, "2026-12-14")), url)["status"], expected)

    def test_invalid_receipts_cannot_reference_private_path_or_new_scope(self):
        cases = (receipt(file="../outside.pdf"), receipt(url="https://not-an-approved-source.invalid/a.pdf"),
                 receipt(checked_on="2027-01-17"), receipt(checked_on="2026-11-17"),
                 receipt(transport="download_failed", file="source.pdf"))
        for invalid in cases:
            self.assertEqual(self.check(invalid)["status"], "receipt_input_invalid")

    def test_invalid_or_missing_active_baseline_never_falls_back(self):
        self.assertEqual(self.check(store=self.dir/"absent")["status"], "baseline_missing")
        folder = self.dir/"invalid"
        folder.mkdir()
        (folder/"official-source-cache.json").write_bytes(b"not JSON")
        self.assertEqual(self.check(store=folder)["status"], "baseline_validation_failed")

    def test_actual_cli_refuses_without_dry_run_and_never_writes(self):
        args = [sys.executable, "-B", str(ROOT/"monthly_official_evidence_check.py"), "--month", MONTH,
                "--store", str(self.store)]
        self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)
        result = subprocess.run(args+["--dry-run"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "manual_source_review_pending")
        self.assertEqual(self.before, self.state.read_bytes())
