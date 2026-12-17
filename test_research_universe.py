"""The research universe is a verified-shape pool, not a recommendation list."""
import copy
import importlib
import unittest

import research_universe as u

HARDCODED = (
    ("etf_nav_probe", "CODES"),
    ("holdings_half_v72", "CODES"),
    ("holdings_probe_v68", "CODES"),
    ("income_v59", "CODES"),
    ("research_report", "BANK_SAMPLES"),
    ("settlement_research", "FUNDS"),
    ("settlement_source_cache", "FUNDS"),
)


def hardcoded_codes():
    out = {}
    for module, attr in HARDCODED:
        values = getattr(importlib.import_module(module), attr)
        out[f"{module}.{attr}"] = {str(v).removeprefix("sh.") for v in values}
    return out


class Universe(unittest.TestCase):
    def setUp(self):
        self.data = u.load()

    def test_bundled_universe_valid(self):
        self.assertEqual(len(u.codes(self.data, "stocks")), 12)
        self.assertEqual(len(u.codes(self.data, "etfs")), 7)
        self.assertEqual(len(u.codes(self.data)), 19)
        self.assertEqual(len(self.data["industries"]), 8)
        self.assertEqual(len(self.data["screening_criteria"]), 10)
        self.assertIn("不是最终购买名单", self.data["disclaimer"])

    def test_duplicate_index_group_is_explicit(self):
        groups = {g["index"]: g["codes"] for g in self.data["duplicate_index_groups"]}
        self.assertEqual(set(groups["中证红利低波动指数"]), {"512890", "159525", "563020"})
        self.assertTrue(set(groups["中证红利低波动指数"]).issubset(u.codes(self.data, "etfs")))

    def test_every_hardcoded_probe_code_is_declared(self):
        declared = u.declared_codes(self.data)
        for origin, values in hardcoded_codes().items():
            with self.subTest(origin=origin):
                self.assertEqual(values - declared, set(), f"{origin} uses undeclared codes")
        self.assertEqual(set(u.probe_codes(self.data)), {"511010", "515450", "159399", "600036"})

    def test_rejects_bad_schema(self):
        bad = copy.deepcopy(self.data)
        bad["schema"] = "dpm-research-universe/2"
        with self.assertRaises(ValueError):
            u.validate(bad)

    def test_rejects_claiming_verified_status(self):
        bad = copy.deepcopy(self.data)
        bad["status"] = "verified"
        with self.assertRaises(ValueError):
            u.validate(bad)

    def test_rejects_duplicate_or_malformed_code(self):
        bad = copy.deepcopy(self.data)
        bad["stocks"][1]["code"] = bad["stocks"][0]["code"]
        with self.assertRaises(ValueError):
            u.validate(bad)
        bad = copy.deepcopy(self.data)
        bad["etfs"][0]["code"] = "51289"
        with self.assertRaises(ValueError):
            u.validate(bad)

    def test_rejects_unknown_industry(self):
        bad = copy.deepcopy(self.data)
        bad["stocks"][0]["industry"] = "未登记行业"
        with self.assertRaises(ValueError):
            u.validate(bad)

    def test_rejects_mixed_index_group(self):
        bad = copy.deepcopy(self.data)
        bad["duplicate_index_groups"][0]["codes"].append("510300")
        with self.assertRaises(ValueError):
            u.validate(bad)

    def test_rejects_allocation_not_totaling_100(self):
        bad = copy.deepcopy(self.data)
        bad["allocation_example"]["weights"]["红利低波ETF"] = 39
        with self.assertRaises(ValueError):
            u.validate(bad)

    def test_rejects_probe_exception_inside_pool(self):
        bad = copy.deepcopy(self.data)
        bad["probe_codes_outside_universe"].append({"code": "600900", "reason": "duplicate declaration"})
        with self.assertRaises(ValueError):
            u.validate(bad)

    def test_rejects_unknown_evidence_level(self):
        bad = copy.deepcopy(self.data)
        bad["etfs"][0]["repo_evidence"] = "confirmed"
        with self.assertRaises(ValueError):
            u.validate(bad)


if __name__ == "__main__":
    unittest.main()
