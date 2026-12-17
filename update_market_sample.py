"""Build a sample-channel public snapshot from already-validated probe outputs.

This module never calls a market data endpoint itself. Run the accepted probes first:

    python probe_sources.py sina-etf --out <tmp>/sina-etf.json
    python probe_sources.py sina-stock-jsonp --out <tmp>/sina-stock-jsonp.json
    python probe_sources.py bao --out <tmp>/bao.json
    python update_market_sample.py --etf-probe <tmp>/sina-etf.json --bao-probe <tmp>/bao.json --stock-probe <tmp>/sina-stock-jsonp.json --out data/market-sample.json

Produces an isolated schema-1 sample snapshot; not a production browser import. Unverified quotes,
valuation, dividends and financials stay null/empty: never zero-filled, never
presented as a full market snapshot, never a buy signal.
"""
import argparse
import datetime as dt
import json
import math
import os
import tempfile
import re
from pathlib import Path
from zoneinfo import ZoneInfo

import research_universe as universe

CODE = re.compile(r"[0-9]{6}")
BAO_CODE = re.compile(r"(?:sh|sz|bj)\.([0-9]{6})")


def fail(message):
    raise ValueError(message)


def read_probe(path, scope, source_contains):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(d, dict) or d.get("status") != "probe_only":
        fail("probe_only output required")
    if d.get("scope") != scope or source_contains not in str(d.get("source", "")):
        fail("unexpected probe source")
    if not isinstance(d.get("rows"), list) or not d["rows"]:
        fail("empty probe rows")
    return d


def etf_rows(probe, limit=0):
    out, seen = [], set()
    for r in sorted(probe["rows"], key=lambda x: str(x.get("code"))):
        if not isinstance(r, dict) or r.get("kind") != "etf":
            fail("unexpected ETF probe row")
        c, name, price = r.get("code"), r.get("name"), r.get("price")
        if not isinstance(c, str) or not CODE.fullmatch(c) or c in seen:
            fail(f"invalid or duplicate ETF code: {c}")
        if not isinstance(name, str) or not name.strip():
            fail("missing ETF name")
        if price is not None and (type(price) not in (int, float) or not math.isfinite(price) or not price > 0):
            fail(f"invalid ETF quote: {c}")
        seen.add(c)
        out.append(dict(kind="etf", code=c, name=name, price=price, pe=None, pb=None,
                        annual_years=[], dividend_years=[]))
        if limit and len(out) >= limit:
            break
    return out


def stock_rows(probe):
    out, seen = [], set()
    for r in sorted(probe["rows"], key=lambda x: str(x.get("code"))):
        if not isinstance(r, dict) or r.get("kind") != "stock":
            fail("unexpected stock probe row")
        c, name, price = r.get("code"), r.get("name"), r.get("price")
        if not isinstance(c, str) or not CODE.fullmatch(c) or c in seen:
            fail(f"invalid or duplicate stock code: {c}")
        if not isinstance(name, str) or not name.strip():
            fail("missing stock name")
        if price is not None and (type(price) not in (int, float) or not math.isfinite(price) or not price > 0):
            fail(f"invalid stock quote: {c}")
        seen.add(c)
        out.append(dict(kind="stock", code=c, name=name, price=price, pe=None, pb=None,
                        annual_years=[], dividend_years=[]))
    return out


def bao_rows(probe, universe_data):
    names = {r["code"]: r["name"] for r in universe_data["stocks"]}
    out, outside, latest = [], [], None
    for r in probe["rows"]:
        if not isinstance(r, dict):
            fail("unexpected BaoStock probe row")
        m = BAO_CODE.fullmatch(str(r.get("code", "")))
        monthly = r.get("monthly")
        if not m or not isinstance(monthly, list) or len(monthly) < 24:
            fail("insufficient BaoStock history")
        c = m.group(1)
        tail = monthly[-1]
        if not isinstance(tail, dict) or not isinstance(tail.get("date"), str):
            fail("unexpected BaoStock monthly observation")
        latest = max(latest or tail["date"], tail["date"])
        if c not in names:
            outside.append(c)
            continue
        # Historical unadjusted close is not a current quote or dynamic PE/PB.
        out.append(dict(kind="stock", code=c, name=names[c], price=None, pe=None, pb=None,
                        annual_years=[], dividend_years=[]))
    return out, outside, latest


def report_years(day, years=10):
    # Before July the prior year's distributions may still be underway.
    yr = day.year - 1 if day.month >= 7 else day.year - 2
    return list(range(yr - years + 1, yr + 1))


def build(etf_probe, bao_probe, day, universe_data=None, years=10, limit=0, stock_probe=None):
    if not isinstance(day, dt.date) or not 5 <= years <= 20:
        fail("invalid date or year count")
    universe_data = universe_data or universe.load()
    etf = read_probe(etf_probe, "etf", "AKShare/Sina") if not isinstance(etf_probe, dict) else etf_probe
    bao = read_probe(bao_probe, "five research stocks only", "BaoStock") if not isinstance(bao_probe, dict) else bao_probe
    if stock_probe is not None and not isinstance(stock_probe, dict):
        stock_probe = read_probe(stock_probe, "stock", "AKShare/Sina")
    if not isinstance(etf, dict) or not isinstance(bao, dict):
        fail("probe outputs required")
    if etf.get("status") != "probe_only" or bao.get("status") != "probe_only":
        fail("probe_only outputs required")
    if etf.get("scope") != "etf" or bao.get("scope") != "five research stocks only":
        fail("unexpected probe scope")
    if stock_probe is not None and (stock_probe.get("status") != "probe_only" or stock_probe.get("scope") != "stock"):
        fail("unexpected stock probe")
    if type(limit) is not int or limit < 0:
        fail("invalid ETF limit")
    for probe, source in ((etf, "AKShare/Sina"), (bao, "BaoStock")) + (((stock_probe, "AKShare/Sina"),) if stock_probe is not None else ()):
        if not str(probe.get("source", "")).startswith(source):
            fail("unexpected source")
        if probe.get("fetched_date") != day.isoformat():
            fail("stale or future probe collection date")
    etf_list = etf_rows(etf, limit)
    rows = list(etf_list)
    stocks, outside, latest = bao_rows(bao, universe_data)
    for row in bao["rows"]:
        dates = [dt.date.fromisoformat(m["date"]) for m in row["monthly"]]
        if dates != sorted(set(dates)) or dates[-1] >= day.replace(day=1):
            fail("invalid or future historical month observations")
    quotes = stock_rows(stock_probe) if stock_probe else []
    quote_codes = {r["code"] for r in quotes}
    rows += quotes + [s for s in stocks if s["code"] not in quote_codes]
    if len({(r["kind"], r["code"]) for r in rows}) != len(rows):
        fail("duplicate symbol across sources")
    stock_quotes = None
    if stock_probe:
        stock_quotes = dict(source=stock_probe.get("source"), rows=len(quotes),
                            with_price=sum(r["price"] is not None for r in quotes),
                            request_limit=5000,
                            quote_date_verified=False,
                            note="num=5000 请求上限，不是完整 A 股快照；采集日期不冒充交易日。")
    missing = ["动态 PE/PB", "报告期分红", "财务与资产负债表", "披露持仓", "已核验交易日"]
    if not stock_probe:
        missing.insert(0, "A 股当日行情（新浪 stock_zh_a_spot_sina 本机代理阻断，未重试）")
    return dict(
        schema=1,
        mode="sample",
        quote_date_verified=False,
        fetched_date=day.isoformat(),
        source=("AKShare/Sina ETF 与 A 股基础行情 + BaoStock 五只股票历史估值（小样本通道）；"
                "不含动态PE/PB、报告期分红、财务与持仓"),
        report_years=report_years(day, years),
        rows=rows,
        coverage=dict(
            status="sample_channel_only",
            etf_quotes=dict(source=etf.get("source"), rows=len(etf_list),
                            quote_date_verified=False),
            stock_quotes=stock_quotes,
            stock_valuation=dict(source=bao.get("source"), symbols=len(bao["rows"]),
                                 inside_universe=len(stocks), outside_universe=outside,
                                 universe_stocks_with_quote=[s["code"] for s in stocks if s["code"] in quote_codes],
                                 latest_complete_month=latest, not_current_quotes=True),
            missing=missing,
            channel_notes=["原 stock_zh_a_spot_sina 走明文 HTTP 计数端点，本机代理阻断；"
                           "改用已验收的 jsonp 公开端点 node=hs_a，未重试失败接口、未轮换代理。"],
            note="schema 1 旧快照待补口径；不声称报告期或财务覆盖，不把缺失估值当零值，不是完整市场快照。",
        ),
    )


def publish_sample(path, data):
    path = Path(path)
    if path.name != "market-sample.json" or data.get("mode") != "sample":
        fail("only isolated market-sample.json output is allowed")
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        if old.get("mode") != "sample" or data["fetched_date"] < old["fetched_date"] or len(data["rows"]) < .85 * len(old["rows"]):
            fail("refuse live, stale or sharply reduced replacement")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
            temp = Path(f.name)
            json.dump(data, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        os.replace(temp, path)
    finally:
        if temp and temp.exists():
            temp.unlink()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--etf-probe", type=Path, required=True)
    p.add_argument("--bao-probe", type=Path, required=True)
    p.add_argument("--stock-probe", type=Path, help="optional accepted A-share quote probe")
    p.add_argument("--out", type=Path, default=Path("data/market-sample.json"))
    p.add_argument("--years", type=int, default=10, choices=range(5, 21))
    p.add_argument("--limit", type=int, default=0, help="max ETF rows (0 = all); sample verification only")
    a = p.parse_args()
    day = dt.datetime.now(ZoneInfo("Asia/Shanghai")).date()
    etf = read_probe(a.etf_probe, "etf", "AKShare/Sina")
    bao = read_probe(a.bao_probe, "five research stocks only", "BaoStock")
    stock = read_probe(a.stock_probe, "stock", "AKShare/Sina") if a.stock_probe else None
    data = build(etf, bao, day, years=a.years, limit=a.limit, stock_probe=stock)
    publish_sample(a.out, data)
    stocks = sum(r["kind"] == "stock" for r in data["rows"])
    print(f'Wrote {len(data["rows"])} rows ({len(data["rows"]) - stocks} ETF, {stocks} stocks): {a.out}')


if __name__ == "__main__":
    main()
