"""Isolated offline acceptance for versioned official-source metadata."""
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import settlement_source_cache as s

ROOT = Path(__file__).resolve().parent
BASE = (ROOT/"data/official_etf_sources_v1.json").read_bytes()
MANIFEST = json.loads((ROOT/"data/official_etf_sources_v1.manifest.json").read_text())
TODAY = date(2026, 12, 30)


def build(data, parent=None):
    raw = json.dumps(data).encode()
    manifest = dict(MANIFEST, revision=data["revision"], reviewed_on=data["reviewed_on"], window=data["window"],
                    funds=sorted(data["funds"]), bytes=len(raw), sha256=sha256(raw).hexdigest(),
                    fact_counts={k: len(v) for k, v in data["funds"].items()}, previous_sha256=parent)
    return raw, manifest


def successor():
    data = s.decode(BASE)
    data["revision"] = 2
    data["reviewed_on"] = "2026-12-18"
    return data


class SourceCache(unittest.TestCase):
    def setUp(self):
        self.scratch = TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.store = self.root/"store"
        self.state = self.store/"official-source-cache.json"

    def call(self, *argv):
        return subprocess.run([sys.executable, "-B", str(ROOT/"settlement_source_cache.py"), *map(str, argv)],
                              capture_output=True, text=True)

    def seed(self):
        self.assertEqual(s.promote(BASE, MANIFEST, self.store, TODAY), "promoted")
        return self.state.read_bytes()

    def test_bundled_snapshot_validate_cli(self):
        got = self.call("validate")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(json.loads(got.stdout)["fact_counts"], {"511010": 6, "512890": 2})
        self.assertFalse(self.state.exists())

    def test_successful_atomic_upgrade_and_previous_byte_identity(self):
        first = self.seed()
        raw, manifest = build(successor(), MANIFEST["sha256"])
        self.assertEqual(s.promote(raw, manifest, self.store, TODAY), "promoted")
        changed = self.state.read_bytes()
        self.assertNotEqual(first, changed)
        self.assertEqual(s.promote(raw, manifest, self.store, TODAY), "unchanged")
        self.assertEqual(changed, self.state.read_bytes())
        state = s.read_state(self.state, TODAY)
        self.assertEqual(state["previous"]["payload"].encode(), BASE)
        self.assertEqual(state["current"]["payload"].encode(), raw)
        self.assertEqual(list(self.store.iterdir()), [self.state])

    def test_read_failures_keep_old_snapshot_byte_for_byte(self):
        old = self.seed()
        staged = self.root/"downloaded.json"
        man = self.root/"downloaded.manifest.json"
        man.write_text(json.dumps(MANIFEST))
        for content in (None, b"", BASE[:20]):
            if content is not None:
                staged.write_bytes(content)
            got = self.call("promote", "--snapshot", staged, "--manifest", man, "--store", self.store)
            self.assertEqual(got.returncode, 1)
            self.assertEqual(got.stdout, "")
            self.assertEqual(old, self.state.read_bytes())
        staged.write_bytes(BASE)
        man.unlink()
        got = self.call("promote", "--snapshot", staged, "--manifest", man, "--store", self.store)
        self.assertEqual(got.returncode, 1)
        self.assertEqual(old, self.state.read_bytes())

    def test_replace_or_fsync_failure_is_atomic(self):
        old = self.seed()
        raw, manifest = build(successor(), MANIFEST["sha256"])
        for point in ("replace", "fsync"):
            with self.subTest(point=point), patch.object(s.os, point, side_effect=OSError("synthetic write failure")):
                with self.assertRaises(OSError):
                    s.promote(raw, manifest, self.store, TODAY)
                self.assertEqual(self.state.read_bytes(), old)
                self.assertEqual(list(self.store.iterdir()), [self.state])

    def test_competing_writer_is_rejected_without_touching_previous(self):
        old = self.seed()
        lock = self.store/".promote.lock"
        lock.mkdir()
        raw, manifest = build(successor(), MANIFEST["sha256"])
        with self.assertRaises(FileExistsError):
            s.promote(raw, manifest, self.store, TODAY)
        self.assertTrue(lock.is_dir())
        self.assertEqual(old, self.state.read_bytes())

    def test_integrity_scope_manifest_and_schema(self):
        old = self.seed()
        raw, m = build(successor(), MANIFEST["sha256"])
        variants = [(raw+b" ", m), (raw, m|{"payload_schema": "unknown/2"}),
                    (raw, m|{"schema": "unknown/2"}), (raw, m|{"bytes": True}),
                    (raw, m|{"funds": ["511010"]}), (raw, m|{"fact_counts": {"511010": 5, "512890": 2}}),
                    (raw, m|{"reviewed_on":"2026-12-29"})]
        for data, manifest in variants:
            with self.subTest(manifest=manifest), self.assertRaises(ValueError):
                s.promote(data, manifest, self.store, TODAY)
            self.assertEqual(old, self.state.read_bytes())

    def test_compatibility_non_regression_and_private_data_rejections(self):
        old = self.seed()
        def remove_fund(x): x["funds"].pop("512890")
        def shorten(x): x["window"]["start"] = "2022-02-01"
        def drop_fact(x): x["funds"]["511010"].pop()
        def change_fact(x): x["funds"]["511010"][0]["cny_per_unit"] = "1.46"
        def amount_zero(x): x["funds"]["511010"][0]["cny_per_unit"] = "0.00"
        def future(x): x["reviewed_on"] = "2028-12-18"
        def skip(x): x["revision"] = 3
        def no_gaps(x): x["limitations"]["gaps"].pop()
        def duplicate(x): x["funds"]["512890"].append(x["funds"]["512890"][0] | {"id": "duplicate"})
        def add_raw(x): x["raw_nav"] = [1., 2., 3.]
        def bad_dates(x): x["funds"]["511010"][0]["pay_on"] = "2025-05-26"
        def wrong_url(x): x["funds"]["511010"][0]["url"] = x["funds"]["511010"][0]["url"].replace("511010", "512890")
        def third_party(x): x["funds"]["511010"][0]["url"] = x["funds"]["511010"][0]["url"].replace("sse.com.cn", "sse.com.cn.example.invalid")
        for edit in (remove_fund, shorten, drop_fact, change_fact, amount_zero, future, skip, no_gaps, duplicate, add_raw, bad_dates, wrong_url, third_party):
            data = successor()
            edit(data)
            raw, manifest = build(data, MANIFEST["sha256"])
            with self.subTest(edit=edit.__name__), self.assertRaises(ValueError):
                s.promote(raw, manifest, self.store, TODAY)
            self.assertEqual(old, self.state.read_bytes())
        for parent in ("0"*64, None):
            with self.assertRaises(ValueError):
                s.promote(*build(successor(), parent), self.store, TODAY)
        self.assertEqual(old, self.state.read_bytes())

    def test_verified_extra_fact_upgrades_without_claiming_coverage(self):
        old = self.seed()
        data = successor()
        # Synthetic new closed-period evidence. Neither input nor URL is fetched or published.
        more = deepcopy(data["funds"]["512890"][1])
        more.update({"id": "synthetic-x", "url": more["url"].replace("6M9S", "TEST"),
                     "from": "2026-06-01", "through": "2026-06-30"})
        data["funds"]["512890"].append(more)
        raw, manifest = build(data, MANIFEST["sha256"])
        self.assertEqual(s.promote(raw, manifest, self.store, TODAY), "promoted")
        self.assertNotEqual(old, self.state.read_bytes())
        self.assertEqual(s.decode(raw)["limitations"]["official_event_coverage"], "partial")

    def test_legacy_market_or_private_cache_is_not_overwritten(self):
        self.store.mkdir()
        legacy = b'{"schema":2,"mode":"live","rows":[]}'
        self.state.write_bytes(legacy)
        with self.assertRaises(ValueError):
            s.promote(BASE, MANIFEST, self.store, TODAY)
        self.assertEqual(legacy, self.state.read_bytes())

    def test_snapshot_with_duplicate_json_fields_not_accepted(self):
        raw = BASE.replace(b'"revision": 1', b'"revision": 1, "revision": 1', 1)
        manifest = MANIFEST|{"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
        with self.assertRaisesRegex(ValueError, "Duplicate JSON"):
            s.promote(raw, manifest, self.store, TODAY)
        self.assertFalse(self.state.exists())

    def test_cli_seed_is_idempotent_and_status_distinguishes_previous(self):
        for expected in ("promoted", "unchanged"):
            got = self.call("promote", "--store", self.store)
            self.assertEqual(got.returncode, 0, got.stderr)
            self.assertEqual(json.loads(got.stdout)["result"], expected)
        result = self.call("status", "--store", self.store)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"current": MANIFEST, "previous": None})


if __name__ == "__main__":
    unittest.main()
