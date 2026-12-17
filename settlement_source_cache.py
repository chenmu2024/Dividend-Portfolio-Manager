"""Validate and promote local ETF public-source metadata; never download or publish NAV."""
import argparse
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import mkstemp

SNAPSHOT = "dpm-etf-official-source-metadata/1"
MANIFEST = "dpm-etf-official-source-manifest/1"
STATE = "dpm-etf-official-source-cache/1"
FUNDS = ("511010", "512890")
MIN_SIZE, MAX_SIZE = 1, 64 * 1024
GAPS = {
    "511010_cash_complete_through_cutoff", "511010_splits_complete_through_cutoff",
    "512890_cash_complete_through_cutoff", "512890_splits_complete_through_cutoff",
}
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
ID = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
DIGEST = re.compile(r"[a-f0-9]{64}")


def fail(reason):
    raise ValueError(reason)


def fields(obj, keys, label):
    if not isinstance(obj, dict) or set(obj) != set(keys.split()):
        fail(f"Unexpected {label} fields")


def unique_objects(items):
    result = dict(items)
    if len(result) != len(items):
        fail("Duplicate JSON key")
    return result


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_objects,
                      parse_constant=lambda _: fail("Non-finite JSON number"))


def read(path, limit=MAX_SIZE):
    if path.is_symlink() or not path.is_file():
        fail("Input is missing or is not a regular file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not MIN_SIZE <= len(raw) <= limit:
        fail("Missing, empty or oversized input")
    return raw


def iso(value):
    if not isinstance(value, str) or not DATE.fullmatch(value):
        fail("Expected ISO calendar date")
    return date.fromisoformat(value)


def validate_source(fact, code, published):
    # Only pinned official fund-specific PDF paths; this is a format check, not source authentication.
    url = fact["url"]
    day = published.isoformat()
    if not isinstance(url, str):
        fail("Invalid official source URL")
    exchange = re.fullmatch(
        rf"https://www\.sse\.com\.cn/disclosure/fund/announcement/c/new/{day}/{code}_{day.replace('-', '')}_[A-Za-z0-9]+\.pdf",
        url,
    )
    issuer = code == "511010" and fact["kind"] == "cash_dividend" and re.fullmatch(
        rf"https://st\.gtfund\.com/{{1,2}}GSGG/{day.replace('-', '/')}/[0-9]+\.PDF",
        url,
    )
    if not (exchange or issuer):
        fail("Official source host, path, fund or date does not match")


def verify(raw, manifest, today):
    fields(manifest, "schema payload_schema revision reviewed_on window funds fact_counts bytes sha256 previous_sha256", "manifest")
    digest = manifest["sha256"]
    if (manifest["schema"] != MANIFEST or manifest["payload_schema"] != SNAPSHOT or
            not isinstance(digest, str) or not DIGEST.fullmatch(digest) or
            type(manifest["bytes"]) is not int or manifest["bytes"] != len(raw) or
            not MIN_SIZE <= len(raw) <= MAX_SIZE or sha256(raw).hexdigest() != digest):
        fail("Manifest schema, size or SHA-256 mismatch")
    data = decode(raw)
    fields(data, "schema revision reviewed_on window funds limitations", "snapshot")
    if data["schema"] != SNAPSHOT or type(data["revision"]) is not int or data["revision"] < 1:
        fail("Unsupported snapshot schema or revision")
    if type(manifest["revision"]) is not int or any(
        manifest[key] != data[key] for key in ("revision", "reviewed_on", "window")
    ):
        fail("Manifest metadata mismatch")
    parent = manifest["previous_sha256"]
    if data["revision"] == 1:
        if parent is not None:
            fail("First revision must have no parent digest")
    elif not isinstance(parent, str) or not DIGEST.fullmatch(parent) or parent == digest:
        fail("Later revision must name a distinct parent digest")
    fields(data["window"], "start end", "window")
    start, end = [iso(data["window"][key]) for key in ("start", "end")]
    reviewed = iso(data["reviewed_on"])
    if not start < end <= reviewed <= today:
        fail("Inverted or future snapshot dates")
    fields(data["funds"], " ".join(FUNDS), "funds")
    if manifest["funds"] != list(FUNDS):
        fail("Manifest fund coverage mismatch")
    limits = data["limitations"]
    fields(limits, "official_event_coverage nav_redistribution gaps", "limitations")
    if (limits["official_event_coverage"] != "partial" or
            limits["nav_redistribution"] != "not_verified_no_data_included" or
            not isinstance(limits["gaps"], list) or set(limits["gaps"]) != GAPS or
            len(limits["gaps"]) != len(GAPS)):
        fail("Do not imply complete event coverage or permission to redistribute NAV")
    fields(manifest["fact_counts"], " ".join(FUNDS), "fact counts")
    seen_ids = set()
    for code in FUNDS:
        bucket = data["funds"][code]
        if not isinstance(bucket, list) or not bucket or type(manifest["fact_counts"][code]) is not int or (
            len(bucket) != manifest["fact_counts"][code]
        ):
            fail("Manifest fact coverage mismatch")
        cash, empty_cash, observed_periods = set(), [], set()
        for fact in bucket:
            kind = fact.get("kind") if isinstance(fact, dict) else None
            shared = "id kind url published_on"
            if kind == "cash_dividend":
                fields(fact, shared + " record_on ex_on pay_on cny_per_unit fund_auto_reinvestment", "cash fact")
            elif kind in ("no_cash_dividend", "no_share_split"):
                fields(fact, shared + " from through", "period fact")
            else:
                fail("Unsupported official fact type")
            if not isinstance(fact["id"], str) or not ID.fullmatch(fact["id"]) or fact["id"] in seen_ids:
                fail("Unexpected or duplicate fact ID")
            seen_ids.add(fact["id"])
            publication = iso(fact["published_on"])
            if publication > reviewed:
                fail("Fact was not published by review date")
            validate_source(fact, code, publication)
            if kind == "cash_dividend":
                record, ex, pay = [iso(fact[k]) for k in ("record_on", "ex_on", "pay_on")]
                amount = fact["cny_per_unit"]
                if (not start <= publication <= record <= ex <= pay <= end or ex in cash or
                      not isinstance(amount, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,3})(?:\.[0-9]{1,8})?", amount) or
                      not any(ch in "123456789" for ch in amount) or fact["fund_auto_reinvestment"] is not False):
                    fail("Invalid or duplicate cash event")
                cash.add(ex)
            else:
                a, b = iso(fact["from"]), iso(fact["through"])
                if not start <= a <= b <= end or publication < b or (kind, a, b) in observed_periods:
                    fail("Invalid or duplicate fact period")
                observed_periods.add((kind, a, b))
                if kind == "no_cash_dividend":
                    empty_cash.append((a, b))
        if any(a <= event <= b for a, b in empty_cash for event in cash):
            fail("Conflicting cash evidence")
    return data


def read_state(path, today):
    if not path.exists() and not path.is_symlink():
        return {"schema": STATE, "current": None, "previous": None}
    state = decode(read(path, 5 * MAX_SIZE))
    fields(state, "schema current previous", "state")
    if state["schema"] != STATE or state["current"] is None:
        fail("Incompatible cache state")
    for entry in (state["current"], state["previous"]):
        if entry is not None:
            fields(entry, "manifest payload", "state entry")
            if not isinstance(entry["payload"], str):
                fail("Invalid cached payload")
            verify(entry["payload"].encode("utf-8"), entry["manifest"], today)
    current, previous = state["current"]["manifest"], state["previous"]
    if previous is not None:
        check_successor(current, previous["manifest"])
    elif current["revision"] != 1:
        fail("Missing immediate previous revision")
    return state


def check_successor(new, old):
    if new["revision"] != old["revision"] + 1 or new["previous_sha256"] != old["sha256"]:
        fail("Stale, skipped or unrelated candidate revision")
    if (new["reviewed_on"] < old["reviewed_on"] or
            new["window"]["start"] > old["window"]["start"] or new["window"]["end"] < old["window"]["end"]):
        fail("Candidate date or window coverage regresses")


def atomic_replace(path, state):
    fd, tmp = mkstemp(dir=path.parent, prefix=".source-stage-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(json.dumps(state, ensure_ascii=False, allow_nan=False,
                                    separators=(",", ":")).encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def promote(raw, manifest, store, today):
    data = verify(raw, manifest, today)
    store = store.expanduser().resolve()
    if any((folder / ".git").exists() for folder in (store, *store.parents)):
        fail("Source cache must stay outside a Git checkout")
    store.mkdir(parents=True, exist_ok=True)
    lock = store / ".promote.lock"
    lock.mkdir()  # Concurrent writers fail closed; no old-data read before obtaining this lock.
    try:
        path = store / "official-source-cache.json"
        state = read_state(path, today)
        previous = state["current"]
        if previous is None:
            if manifest["revision"] != 1:
                fail("Missing initial revision")
        elif manifest == previous["manifest"]:
            return "unchanged"
        else:
            check_successor(manifest, previous["manifest"])
            prior = decode(previous["payload"].encode("utf-8"))
            for code in FUNDS:
                if any(fact not in data["funds"][code] for fact in prior["funds"][code]):
                    fail("Candidate drops or changes a verified fact")
        new = {"schema": STATE, "current": {"manifest": manifest, "payload": raw.decode("utf-8")},
               "previous": previous}
        atomic_replace(path, new)
        return "promoted"
    finally:
        lock.rmdir()


def main(argv=None):
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for verb in ("validate", "promote"):
        command = actions.add_parser(verb)
        command.add_argument("--snapshot", type=Path, default=root/"data/official_etf_sources_v1.json")
        command.add_argument("--manifest", type=Path, default=root/"data/official_etf_sources_v1.manifest.json")
        if verb == "promote":
            command.add_argument("--store", required=True, type=Path)
    actions.add_parser("status").add_argument("--store", required=True, type=Path)
    args = parser.parse_args(argv)
    today = datetime.now(timezone(timedelta(hours=8))).date()
    try:
        if args.action == "status":
            store = args.store.expanduser().resolve()
            state = read_state(store/"official-source-cache.json", today)
            report = {key: entry["manifest"] if (entry := state[key]) is not None else None
                      for key in ("current", "previous")}
        else:
            raw, manifest = read(args.snapshot), decode(read(args.manifest))
            if args.action == "validate":
                verify(raw, manifest, today)
                result = "validated"
            else:
                result = promote(raw, manifest, args.store, today)
            report = {"result": result, "revision": manifest["revision"], "sha256": manifest["sha256"],
                      "fact_counts": manifest["fact_counts"]}
        print(json.dumps(report, ensure_ascii=False))
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        parser.exit(1, f"Official source snapshot not accepted: {exc}\n")


if __name__ == "__main__":
    main()
