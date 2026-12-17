"""Offline tests: documents and dates in this file are synthetic unless loading bundled v1."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import settlement_source_cache as cache
import stage_settlement_announcement as stage

ROOT = Path(__file__).resolve().parent
RAW = (ROOT/"data/official_etf_sources_v1.json").read_bytes()
MANIFEST = cache.decode((ROOT/"data/official_etf_sources_v1.manifest.json").read_bytes())
TODAY = date(2026, 12, 17)
PDF = b"%PDF-1.4\nsynthetic input for injected text extraction tests\n%%EOF\n"
SOURCE = "https://www.sse.com.cn/disclosure/fund/announcement/c/new/2024-05-22/511010_20240522_TEST.pdf"
TEXT = """上证 5 年期国债交易型开放式指数证券投资基金分红公告
公告送出日期：2024 年 5 月 22 日
基金主代码  511010
本次分红方案（单位：元/10 份基金份额）  8.144
权益登记日   2024 年 5 月 24 日
除息日       2024 年 5 月 27 日
现金红利发放日 2024 年 5 月 30 日
本基金无红利再投资方式。
"""


class StageTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.store = root / "source-store"
        self.dest = root / "separate-stage"
        self.dest.mkdir()
        self.pdf = root / "test-input.pdf"
        self.pdf.write_bytes(PDF)
        self.state = self.store / "official-source-cache.json"
        cache.promote(RAW, MANIFEST, self.store, TODAY)
        self.original = self.state.read_bytes()

    def stage(self, text=TEXT, source=SOURCE, fund="511010", replacement=PDF, digest=None):
        self.pdf.write_bytes(replacement)
        with patch.object(stage, "extract_text", return_value=text) as parser:
            out = stage.stage_from_pdf(self.pdf, digest or sha256(replacement).hexdigest(), source, fund,
                                       self.store, self.dest, TODAY)
            parser.assert_called_once()
            return out

    def old_is_safe(self):
        self.assertEqual(self.state.read_bytes(), self.original)
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_stage_review_promote_and_deduplicate(self):
        event = self.stage()
        self.assertEqual(event["result"], "staged_not_promoted")
        self.assertEqual(event["revision"], 2)
        self.assertEqual(self.state.read_bytes(), self.original)
        folder = Path(event["directory"])
        self.assertEqual({p.name for p in folder.iterdir()}, {"snapshot.json", "manifest.json", "source-check.json"})
        raw = (folder/"snapshot.json").read_bytes()
        manifest = cache.decode((folder/"manifest.json").read_bytes())
        data = cache.verify(raw, manifest, TODAY)
        self.assertEqual(manifest["previous_sha256"], MANIFEST["sha256"])
        self.assertEqual(json.loads((folder/"source-check.json").read_text())["source_sha256"], sha256(PDF).hexdigest())
        matching = [fact for fact in data["funds"]["511010"] if fact["id"] == event["id"]]
        self.assertEqual(len(matching), 1)
        self.assertEqual((matching[0]["cny_per_unit"], matching[0]["pay_on"]), ("0.8144", "2024-05-30"))
        self.assertEqual(data["limitations"], cache.decode(RAW)["limitations"])
        self.assertEqual(cache.promote(raw, manifest, self.store, TODAY), "promoted")
        self.assertEqual(cache.read_state(self.state, TODAY)["previous"]["payload"].encode(), RAW)
        duplicate = self.stage()
        self.assertEqual(duplicate["result"], "already_recorded")
        self.assertEqual(list(self.dest.iterdir()), [folder])

    def test_html_and_truncation_rejected_before_pdf_parser(self):
        for wrong in (b"<html>502 Bad Gateway</html>", b"%PDF-1.4\nIncomplete\n", b""):
            self.pdf.write_bytes(wrong)
            with self.subTest(wrong=wrong), patch.object(stage, "extract_text") as extractor:
                with self.assertRaises(ValueError):
                    stage.stage_from_pdf(self.pdf, sha256(wrong).hexdigest(), SOURCE, "511010",
                                         self.store, self.dest, TODAY)
                extractor.assert_not_called()
                self.old_is_safe()

    def test_digest_mismatch_rejected_before_pdf_parser(self):
        with patch.object(stage, "extract_text") as extractor, self.assertRaisesRegex(ValueError, "SHA-256"):
            stage.stage_from_pdf(self.pdf, "0"*64, SOURCE, "511010", self.store, self.dest, TODAY)
        extractor.assert_not_called()
        self.old_is_safe()

    def test_blank_ambiguous_or_nonpositive_table_never_becomes_zero(self):
        edits = (
            "", TEXT.replace("基金分红公告", "基金年度报告"),
            TEXT.replace("8.144", ""), TEXT.replace("8.144", "—"),
            TEXT.replace("8.144", "0.00"), TEXT.replace("8.144", "-8.144"),
            TEXT.replace("现金红利发放日", "空白"), TEXT + "\n现金红利发放日 2024 年 5 月 31 日",
            TEXT.replace("本基金无红利再投资方式", "未披露"),
        )
        for text in edits:
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.stage(text)
            self.old_is_safe()

    def test_bad_official_scope_does_not_stage(self):
        variants = (
            (TEXT, SOURCE.replace("www.sse.com.cn", "www.sse.com.cn.example.invalid"), "511010"),
            (TEXT, SOURCE.replace("2024-05-22", "2024-05-23"), "511010"),
            (TEXT, SOURCE, "512890"),
            (TEXT.replace("511010", "512890"), SOURCE, "512890"),
            (TEXT.replace("2024 年", "2026 年").replace("5 月", "12 月"),
             SOURCE.replace("2024-05-22", "2026-12-22").replace("20240522", "20261222"), "511010"),
        )
        for text, source, fund in variants:
            with self.subTest(source=source, fund=fund), self.assertRaises(ValueError):
                self.stage(text, source, fund)
            self.old_is_safe()

    def test_known_conflicting_cash_event_cannot_replace_prior(self):
        source = SOURCE.replace("2024-05-22", "2026-06-22").replace("20240522", "20260622")
        overlap = TEXT.replace("2024 年", "2026 年").replace("5 月", "6 月").replace("27 日", "25 日")
        with self.assertRaisesRegex(ValueError, "Conflicts"):
            self.stage(overlap.replace("8.144", "9.144"), source)
        self.old_is_safe()

    def test_supported_per_unit_amount_is_not_divided_by_ten(self):
        fact = stage.cash_fact(TEXT.replace("元/10 份", "元/份"), "511010", SOURCE)
        self.assertEqual(fact["cny_per_unit"], "8.144")

    def test_invalid_pdf_extractor_and_missing_utility_fail_closed(self):
        with patch.object(stage.shutil, "which", return_value=None), self.assertRaisesRegex(ValueError, "pdftotext"):
            stage.stage_from_pdf(self.pdf, sha256(PDF).hexdigest(), SOURCE, "511010", self.store, self.dest, TODAY)
        self.old_is_safe()
        with patch.object(stage.shutil, "which", return_value="/fake/pdftotext"), patch.object(
                stage.subprocess, "run", return_value=stage.subprocess.CompletedProcess([], 1, b"", b"broken")):
            with self.assertRaisesRegex(ValueError, "Could not read"):
                stage.stage_from_pdf(self.pdf, sha256(PDF).hexdigest(), SOURCE, "511010",
                                     self.store, self.dest, TODAY)
        self.old_is_safe()
