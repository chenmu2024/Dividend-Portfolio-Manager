"""Single source of truth for the A-share dividend research pool.

Research targets only, never a buy list: no scoring, no ranking, no signals,
no network. Fail closed on any structural or evidence-status deviation.
"""
import datetime as dt
import json
import re
from pathlib import Path

SCHEMA = "dpm-research-universe/1"
ROOT = Path(__file__).resolve().parent
PATH = ROOT / "data" / "research_universe.json"
CODE = re.compile(r"[0-9]{6}")
EVIDENCE = ("none", "probe_only", "extensive")
ETF_FIELDS = {"code", "name", "index", "characteristic", "repo_evidence"}
STOCK_FIELDS = {"code", "name", "industry", "research_value", "repo_evidence"}
INDUSTRY_FIELDS = {"name", "representative_stocks", "income_advantage", "primary_risk"}


def fail(message):
    raise ValueError(message)


def _codes(rows, label, fields, seen):
    if not isinstance(rows, list) or not rows:
        fail(f"{label} must be a non-empty list")
    out = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != fields:
            fail(f"unexpected {label} fields")
        code = row["code"]
        if not isinstance(code, str) or not CODE.fullmatch(code) or code in seen:
            fail(f"invalid or duplicate {label} code: {code}")
        if row["repo_evidence"] not in EVIDENCE:
            fail(f"unexpected repo_evidence for {code}")
        if any(not isinstance(row[k], str) or not row[k].strip() for k in fields - {"code", "repo_evidence"}):
            fail(f"missing {label} description for {code}")
        seen.add(code)
        out.append(code)
    return out


def validate(d):
    if not isinstance(d, dict) or d.get("schema") != SCHEMA:
        fail("unexpected research universe schema")
    if d.get("status") != "research_pool_unverified":
        fail("research pool must stay explicitly unverified")
    if not isinstance(d.get("disclaimer"), str) or "不是最终购买名单" not in d["disclaimer"]:
        fail("research pool disclaimer required")
    try:
        if dt.date.fromisoformat(d["reviewed_on"]).isoformat() != d["reviewed_on"]:
            fail("invalid reviewed_on")
    except (KeyError, TypeError, ValueError):
        fail("invalid reviewed_on")
    if not isinstance(d.get("principles"), list) or not all(isinstance(x, str) and x.strip() for x in d["principles"]):
        fail("principles required")

    industries = d.get("industries")
    if not isinstance(industries, list) or len(industries) != 8:
        fail("eight industries expected")
    names = set()
    for row in industries:
        if not isinstance(row, dict) or set(row) != INDUSTRY_FIELDS or row["name"] in names:
            fail("unexpected or duplicate industry")
        if not isinstance(row["representative_stocks"], list) or not row["representative_stocks"]:
            fail("industry representative stocks required")
        names.add(row["name"])

    seen = set()
    etfs = _codes(d.get("etfs"), "etfs", ETF_FIELDS, seen)
    stocks = _codes(d.get("stocks"), "stocks", STOCK_FIELDS, seen)
    for row in d["stocks"]:
        if row["industry"] not in names:
            fail(f"unknown industry for {row['code']}")

    groups = d.get("duplicate_index_groups")
    if not isinstance(groups, list):
        fail("duplicate_index_groups required")
    index_by_code = {r["code"]: r["index"] for r in d["etfs"]}
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("codes"), list) or len(group["codes"]) < 2:
            fail("invalid duplicate index group")
        if any(c not in etfs for c in group["codes"]):
            fail("duplicate index group references unknown ETF")
        if len({index_by_code[c] for c in group["codes"]}) != 1:
            fail("duplicate index group mixes different indices")

    criteria = d.get("screening_criteria")
    if not isinstance(criteria, list) or len(criteria) != 10 or any(
        not isinstance(x, dict) or set(x) != {"metric", "reference"} for x in criteria
    ):
        fail("ten screening criteria expected")

    tax = d.get("tax_policy")
    if not isinstance(tax, dict) or [b.get("rate") for b in tax.get("brackets", [])] != ["20%", "10%", "暂免征收"]:
        fail("unexpected dividend tax brackets")

    weights = (d.get("allocation_example") or {}).get("weights")
    if not isinstance(weights, dict) or sum(weights.values()) != 100:
        fail("allocation example must total 100")

    probes = d.get("probe_codes_outside_universe")
    if not isinstance(probes, list) or not probes:
        fail("probe exceptions required")
    for row in probes:
        if not isinstance(row, dict) or set(row) != {"code", "reason"}:
            fail("unexpected probe exception fields")
        if not isinstance(row["code"], str) or not CODE.fullmatch(row["code"]) or row["code"] in seen:
            fail(f"invalid probe exception: {row['code']}")
        if not isinstance(row["reason"], str) or not row["reason"].strip():
            fail("probe exception reason required")
        seen.add(row["code"])
    return d


def load(path=None):
    return validate(json.loads((Path(path) if path else PATH).read_text(encoding="utf-8")))


def codes(d, kind="all"):
    """Codes in the research pool; kind is stocks, etfs or all."""
    if kind not in ("stocks", "etfs", "all"):
        fail("unknown kind")
    out = []
    if kind in ("stocks", "all"):
        out += [r["code"] for r in d["stocks"]]
    if kind in ("etfs", "all"):
        out += [r["code"] for r in d["etfs"]]
    return out


def probe_codes(d):
    return [r["code"] for r in d["probe_codes_outside_universe"]]


def declared_codes(d):
    """Every code the repository is allowed to hard-code in probe scripts."""
    return set(codes(d)) | set(probe_codes(d))
