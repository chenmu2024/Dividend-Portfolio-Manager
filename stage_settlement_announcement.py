"""Stage one manually reviewed official cash-dividend PDF; never promote it automatically."""
import argparse
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import mkdtemp
import unicodedata

import settlement_source_cache as cache

MAX_PDF = 6 * 1024 * 1024
MAX_TEXT = 192 * 1024
CHINA = timezone(timedelta(hours=8))
DATE = r"([0-9]{4})年([0-9]{1,2})月([0-9]{1,2})日"


def read_pdf(path, expected_sha):
    raw = cache.read(path, MAX_PDF)
    if not cache.DIGEST.fullmatch(expected_sha) or sha256(raw).hexdigest() != expected_sha:
        raise ValueError("PDF SHA-256 does not match the reviewed source")
    if not raw.startswith(b"%PDF-") or not raw.rstrip().endswith(b"%%EOF"):
        raise ValueError("Not a complete PDF; response could be an error page or truncated download")
    return raw


def extract_text(raw):
    exe = shutil.which("pdftotext")
    if exe is None:
        raise ValueError("Install the free pdftotext utility before processing a reviewed PDF")
    # Only the two pages where supported dividend notices list the allocation and key dates.
    extracted = subprocess.run([exe, "-f", "1", "-l", "2", "-layout", "-enc", "UTF-8", "-", "-"],
                               input=raw, capture_output=True, timeout=10, check=False)
    if extracted.returncode or len(extracted.stdout) > MAX_TEXT:
        raise ValueError("Could not read the PDF cash table; no candidate created")
    text = extracted.stdout.decode("utf-8")
    if not text.strip():
        raise ValueError("No PDF text layer; OCR or a manual source review is required")
    return text


def exactly_one(pattern, text, field):
    values = re.findall(pattern, text)
    if len(values) != 1:
        raise ValueError(f"Missing or ambiguous {field}; no fact inferred")
    return values[0]


def cash_fact(text, requested_code, url):
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    if not re.search(r"基金分红公告", text):
        raise ValueError("Not the supported cash-dividend notice; blank reports are not zero")
    code = exactly_one(r"基金(?:主)?代码:?([0-9]{6})(?![0-9])", text, "fund code")
    if requested_code not in cache.FUNDS or code != requested_code:
        raise ValueError("PDF fund code differs from the requested fund")

    def find_date(label):
        y, m, d = exactly_one(label + r":?" + DATE, text, label)
        return date(int(y), int(m), int(d)).isoformat()

    announced = find_date("公告送出日期")
    record = find_date("权益登记日")
    ex = find_date("除息日")
    pay = find_date("现金红利发放日")
    size, cash = exactly_one(
        r"本次分红方案\(单位:元/(10|1)?份基金份额\):?([0-9]{1,4}(?:\.[0-9]{1,6})?)(?![0-9.])",
        text, "explicit CNY cash amount with one- or ten-unit basis",
    )
    amount = Decimal(cash) / Decimal(size or "1")
    if amount <= 0:
        raise ValueError("Missing or nonpositive dividend is not evidence of no distribution")
    if not re.search(r"本基金(?:无红利再投资方式|不提供红利再投资(?:方式)?)", text):
        raise ValueError("Automatic reinvestment terms were not explicit for this parser")
    return {"id": f"{code}-cash-{ex}", "kind": "cash_dividend", "url": url, "published_on": announced,
            "record_on": record, "ex_on": ex, "pay_on": pay, "cny_per_unit": format(amount.normalize(), "f"),
            "fund_auto_reinvestment": False}


def encode(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def build_candidate(store, fund, fact, today):
    current = cache.read_state(store.expanduser().resolve() / "official-source-cache.json", today)["current"]
    if current is None:
        raise ValueError("Seed the existing local cache before staging a successor")
    old = current["manifest"]
    payload = cache.decode(current["payload"].encode("utf-8"))
    cache.validate_source(fact, fund, cache.iso(fact["published_on"]))
    known = [row for row in payload["funds"][fund] if row["id"] == fact["id"]]
    if known:
        # Equivalent official mirrors are not new facts; disagreement must be reviewed separately.
        def terms(row):
            return {key: row[key] for key in ("record_on", "ex_on", "pay_on", "cny_per_unit", "fund_auto_reinvestment")}
        if terms(known[0]) == terms(fact):
            return None
        raise ValueError("Conflicts with an already recorded event; not an automatic correction")
    if not (cache.iso(payload["window"]["start"]) <= cache.iso(fact["ex_on"]) <=
            cache.iso(fact["pay_on"]) <= cache.iso(payload["window"]["end"])):
        raise ValueError("This cash event does not fit the existing research cutoff")
    payload["funds"][fund].append(fact)
    payload["funds"][fund].sort(key=lambda item: (item["published_on"], item["id"]))
    payload["revision"] = old["revision"] + 1
    payload["reviewed_on"] = today.isoformat()
    raw = encode(payload)
    manifest = dict(old, revision=payload["revision"], reviewed_on=payload["reviewed_on"],
                    fact_counts={code: len(payload["funds"][code]) for code in cache.FUNDS},
                    bytes=len(raw), sha256=sha256(raw).hexdigest(), previous_sha256=old["sha256"])
    cache.check_successor(manifest, old)
    cache.verify(raw, manifest, today)
    return raw, manifest


def stage_from_pdf(pdf, expected_sha, url, fund, store, stage_parent, today):
    raw = read_pdf(pdf, expected_sha)
    fact = cash_fact(extract_text(raw), fund, url)
    result = build_candidate(store, fund, fact, today)
    if result is None:
        return {"result": "already_recorded", "id": fact["id"], "source_sha256": expected_sha}
    candidate, manifest = result
    stage_parent = stage_parent.expanduser().resolve()
    if any((folder / ".git").exists() for folder in (stage_parent, *stage_parent.parents)):
        raise ValueError("Staging should stay outside a Git checkout")
    # A unique isolated stage prevents any caller from overwriting current or other candidate files.
    folder = Path(mkdtemp(dir=stage_parent, prefix=f"etf-source-r{manifest['revision']}-"))
    try:
        (folder / "snapshot.json").write_bytes(candidate)
        (folder / "manifest.json").write_bytes(encode(manifest))
        (folder / "source-check.json").write_bytes(encode(
            {"official_url": url, "source_sha256": expected_sha,
             "fact_id": fact["id"], "input_kind": "reviewed_pdf_cash_notice"}))
    except OSError:
        shutil.rmtree(folder)
        raise
    return {"result": "staged_not_promoted", "directory": str(folder), "id": fact["id"],
            "revision": manifest["revision"], "source_sha256": expected_sha}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", required=True, type=Path, help="saved, reviewed original file")
    parser.add_argument("--source-sha256", required=True, help="SHA-256 of the reviewed PDF bytes")
    parser.add_argument("--url", required=True, help="verified public issuer or Shanghai Exchange PDF URL")
    parser.add_argument("--fund", choices=cache.FUNDS, required=True)
    parser.add_argument("--store", required=True, type=Path, help="existing local evidence cache directory")
    parser.add_argument("--stage-parent", required=True, type=Path, help="separate existing staging directory")
    opts = parser.parse_args(argv)
    try:
        result = stage_from_pdf(opts.pdf, opts.source_sha256, opts.url, opts.fund, opts.store,
                                opts.stage_parent, datetime.now(CHINA).date())
    except (ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired, RecursionError) as exc:
        parser.exit(1, f"Official PDF not staged: {exc}\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
