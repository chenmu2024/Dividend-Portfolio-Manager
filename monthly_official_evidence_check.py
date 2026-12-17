"""Read-only monthly check for manually acquired 511010/512890 official notices."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

import settlement_source_cache as cache
import stage_settlement_announcement as stage

RECEIPTS = "dpm-official-monthly-receipts/1"
OUTPUT = "dpm-official-monthly-check/1"
PIN = {
    # Browser-downloaded issuer original, independently read back with Poppler.
    "https://st.gtfund.com//GSGG/2026/09/15/842733825427.PDF":
        "3c67fc24bc804d1e25b3fceecbda509b42f1348e2fb1d8e32069e5a03f930a93"
}
TRANSPORT = {"download_failed", "no_document_reported", "saved"}
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,79}\.pdf", re.I)
FIELDS = ("record_on", "ex_on", "pay_on", "cny_per_unit", "fund_auto_reinvestment")


def month_ok(value, today):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])", value):
        raise ValueError("invalid check month")
    if cache.iso(value + "-01") > today:
        raise ValueError("check month is in the future")


def make_result(month):
    return {"schema": OUTPUT, "month": month, "mode": "check_only_no_network_or_writes",
            "baseline": None, "official_coverage_complete": False,
            "unknown_is_not_zero": True, "publication_performed": False, "findings": []}


def validate_receipts(batch, month, today):
    cache.fields(batch, "schema month entries", "manual receipt batch")
    if batch["schema"] != RECEIPTS or batch["month"] != month or not isinstance(batch["entries"], list) or len(batch["entries"]) > 12:
        raise ValueError("unexpected receipt month, schema or count")
    known = set()
    for r in batch["entries"]:
        cache.fields(r, "url fund published_on checked_on transport file sha256", "receipt")
        if r["fund"] not in cache.FUNDS or r["transport"] not in TRANSPORT:
            raise ValueError("unknown fund or transport result")
        pub = cache.iso(r["published_on"])
        checked = cache.iso(r["checked_on"])
        if checked > today or checked.isoformat()[:7] != month or checked < pub:
            raise ValueError("receipt dates inconsistent with check month")
        # This only establishes an allowed public URL shape, not that the acquisition succeeded.
        cache.validate_source({"url": r["url"], "kind": "cash_dividend"}, r["fund"], pub)
        if r["url"] in known:
            raise ValueError("duplicate receipt")
        known.add(r["url"])
        if r["transport"] == "saved":
            if (not isinstance(r["file"], str) or not NAME.fullmatch(r["file"]) or
                    not isinstance(r["sha256"], str) or not cache.DIGEST.fullmatch(r["sha256"])):
                raise ValueError("unexpected local PDF name or receipt SHA-256")
        elif r["file"] is not None or r["sha256"] is not None:
            raise ValueError("unsuccessful receipt must not claim a local PDF")
    return batch["entries"]


def inspect_receipt(r, directory, baseline, known_urls, today):
    u = r["url"]
    result = {key: r[key] for key in ("url", "fund", "published_on", "checked_on")}
    if r["transport"] != "saved":
        result["status"] = r["transport"]
        return result
    p = directory / r["file"]
    if p.is_symlink():
        return result | {"status": "validation_failed"}
    if not p.is_file():
        return result | {"status": "downloaded_file_missing"}
    try:
        raw = stage.read_pdf(p, r["sha256"])
    except (OSError, ValueError):
        return result | {"status": "validation_failed"}
    digest = sha256(raw).hexdigest()
    result["source_sha256"] = digest
    if u in PIN and digest != PIN[u]:
        return result | {"status": "known_source_bytes_changed_review_required"}
    if u in known_urls and known_urls[u][1]["kind"] != "cash_dividend":
        return result | {"status": "period_document_requires_manual_reading"}
    try:
        fact = stage.cash_fact(stage.extract_text(raw), r["fund"], u)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return result | {"status": "parse_failed_no_fact"}
    start = cache.iso(baseline["window"]["start"])
    end = cache.iso(baseline["window"]["end"])
    pub, reg, ex, pay = [cache.iso(fact[key]) for key in ("published_on", "record_on", "ex_on", "pay_on")]
    # The file and supplied URL/details must agree before reporting an event identity.
    if fact["published_on"] != r["published_on"] or not pub <= reg <= ex <= pay or pub > today:
        return result | {"status": "document_receipt_mismatch"}
    result["event_id"] = fact["id"]
    if pay > cache.iso(r["checked_on"]):
        return result | {"status": "announced_not_yet_payable_review_required"}
    if not start <= ex <= pay <= end:
        return result | {"status": "outside_current_research_window_review_required"}
    matches = [old for old in baseline["funds"][r["fund"]] if old["id"] == fact["id"]]
    if matches:
        if any(matches[0][key] != fact[key] for key in FIELDS):
            return result | {"status": "conflicting_terms_review_required"}
        if matches[0]["url"] != u:
            return result | {"status": "equivalent_event_new_source_review_required"}
        return result | {"status": "same_record_no_change"}
    if u in known_urls:
        return result | {"status": "known_source_content_changed_review_required"}
    return result | {"status": "new_evidence_review_required"}


def check(month, today, snapshot, manifest, store=None, receipts=None, source_dir=None):
    result = make_result(month)
    try:
        month_ok(month, today)
    except (ValueError, TypeError):
        return result | {"status": "invalid_month"}
    try:
        if store is not None:
            entry = cache.read_state(store.expanduser().resolve() / "official-source-cache.json", today)["current"]
            if entry is None:
                return result | {"status": "baseline_missing"}
            m, raw = entry["manifest"], entry["payload"].encode("utf-8")
            source = "local_verified_cache"
        else:
            m, raw = cache.decode(cache.read(manifest)), cache.read(snapshot)
            source = "bundled_announcement_manifest"
        baseline = cache.verify(raw, m, today)
    except (OSError, ValueError, TypeError, RecursionError):
        return result | {"status": "baseline_validation_failed"}
    result["baseline"] = {"source": source, "revision": m["revision"], "sha256": m["sha256"]}
    known = {}
    for code, facts in baseline["funds"].items():
        for f in facts:
            known[f["url"]] = code, f
    if receipts is not None:
        try:
            records = validate_receipts(cache.decode(cache.read(receipts)), month, today)
        except (OSError, ValueError, TypeError, RecursionError):
            return result | {"status": "receipt_input_invalid"}
        folder = source_dir.expanduser().resolve() if source_dir is not None else None
        if any(r["transport"] == "saved" for r in records) and (folder is None or not folder.is_dir()):
            return result | {"status": "source_directory_missing"}
    else:
        records, folder = [], None
    supplied = {row["url"]: row for row in records}
    result["findings"] = [
        inspect_receipt(supplied[url], folder, baseline, known, today) if url in supplied else
        {"url": url, "fund": known[url][0], "published_on": known[url][1]["published_on"],
         "checked_on": None, "status": "no_receipt_not_checked"}
        for url in sorted(set(known) | set(supplied))
    ]
    if not records:
        result["status"] = "manual_source_review_pending"
    elif all(row["status"] == "same_record_no_change" for row in result["findings"]):
        result["status"] = "listed_sources_unchanged_not_coverage_proof"
    else:
        result["status"] = "check_completed_review_open"
    return result


def main(argv=None):
    root = Path(__file__).resolve().parent
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dry-run", action="store_true", required=True, help="mandatory; never writes")
    p.add_argument("--month", required=True, help="reference month, YYYY-MM")
    p.add_argument("--store", type=Path, help="optional existing local cache (read only)")
    p.add_argument("--snapshot", type=Path, default=root/"data/official_etf_sources_v1.json")
    p.add_argument("--manifest", type=Path, default=root/"data/official_etf_sources_v1.manifest.json")
    p.add_argument("--receipts", type=Path, help="optional manually acquired monthly receipt JSON")
    p.add_argument("--source-dir", type=Path, help="directory of explicitly named reviewed local PDF files")
    a = p.parse_args(argv)
    result = check(a.month, datetime.now(stage.CHINA).date(), a.snapshot, a.manifest,
                   store=a.store, receipts=a.receipts, source_dir=a.source_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] in {"invalid_month", "baseline_missing", "baseline_validation_failed",
                            "receipt_input_invalid", "source_directory_missing"}:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
