"""Evidence-gated three-state screening for the dividend research pool.

Outputs 通过 / 未通过 / 待核 only. Never scores, ranks, recommends or submits
trades. Missing evidence becomes 待核, never 通过 and never a zero value.
"""
import argparse
import datetime as dt
import json
import math
from pathlib import Path
from zoneinfo import ZoneInfo

import analytics_v5
import research_universe as universe

SCHEMA = "dpm-screening-board/1"
OK, NO, UNKNOWN = "通过", "未通过", "待核"
FINANCE = ("银行", "保险", "证券", "券商", "金融", "信托", "租赁", "期货", "多元金融")
ST = ("ST", "退市", "*ST")
RULE_FIELDS = {
    "连续现金分红": "dividend_years",
    "股息率": "dps",
    "分红支付率": "payout_ratio",
    "盈利能力": "profit_positive",
    "经营现金流": "ocf_positive",
    "自由现金流": "fcf_covers_dividend",
    "行业地位": "industry_leader",
    "估值": "valuation_percentile",
    "商业模式": "business_simple",
    "财务风险": "debt_ok",
}


def fail(message):
    raise ValueError(message)


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def valuation_board(bao_probe, day=None):
    """Empirical midpoint rank against prior monthly observations only."""
    day = day or dt.datetime.now(ZoneInfo("Asia/Shanghai")).date()
    if bao_probe.get("status") != "probe_only" or bao_probe.get("scope") != "five research stocks only" or not str(bao_probe.get("source", "")).startswith("BaoStock "):
        fail("unexpected valuation probe")
    fetched = analytics_v5.date(bao_probe.get("fetched_date"))
    if fetched > day:
        fail("future valuation probe")
    out = []
    for row in bao_probe["rows"]:
        monthly = row["monthly"]
        code = str(row["code"]).split(".")[-1]
        if len(monthly) < 25:
            continue
        try:
            days = [analytics_v5.date(m["date"]) for m in monthly]
            if days != sorted(set(days)) or days[-1] >= fetched.replace(day=1) or days[-1] > day:
                continue
        except (KeyError, ValueError, TypeError):
            continue
        for metric, field in (("pe", "pe_ttm"), ("pb", "pb_mrq")):
            current = monthly[-1].get(field)
            if not isinstance(current, (int, float)) or current <= 0:
                out.append(dict(code=code, metric=metric, status="待核", reason="当前观测缺失或非正"))
                continue
            try:
                result = analytics_v5.valuation(dict(
                    mode="fixture", source=bao_probe["source"],
                    asof=(dt.date.fromisoformat(monthly[-1]["date"]) + dt.timedelta(days=1)).isoformat(),
                    metric=metric, basis="BaoStock 月末 peTTM/pbMRQ，不复权收盘口径",
                    current=current,
                    history=[{"date": m["date"], "value": m.get(field)} for m in monthly[:-1]],
                ))
            except (ValueError, TypeError, KeyError):
                out.append(dict(code=code, metric=metric, status="待核", reason="历史观测不合格"))
                continue
            out.append(dict(code=code, metric=metric, status=result["status"],
                            percentile=result["percentile"], valid=result["valid"],
                            reason="未独立核验的单源经验分位，仅供研究，不是买入信号"))
    return out


def rule_table(criteria):
    table = [dict(id=c["metric"], label=c["metric"], reference=c["reference"],
                  evidence_field=_key(c["metric"])) for c in criteria]
    table.append(dict(id="st_name", label="风险名称过滤", reference="排除名称含 ST、退市", evidence_field="行情名称"))
    table.append(dict(id="yield_guard", label="高股息强审查", reference="股息率超过 8% 加强审查", evidence_field="dps / 行情价"))
    return table


def _key(metric):
    return RULE_FIELDS.get(metric, "manual_review")


def _state(ok, reason):
    return dict(status=OK if ok is True else NO if ok is False else UNKNOWN, reason=reason)


def finite_number(v):
    return type(v) in (int, float) and math.isfinite(v)


def check(code, name, industry, price, evidence, valuation, kind, day=None):
    day = day or dt.datetime.now(ZoneInfo("Asia/Shanghai")).date()
    e = evidence.get(code, {})
    finance = any(x in industry for x in FINANCE)
    rows = []

    def add(rule, state):
        rows.append(dict(rule=rule, **state))

    if kind == "etf":
        add("ETF策略比较", _state(None, "个股分红与财务规则不适用；指数策略比较证据未接入"))
        return dict(code=code, name=name, kind=kind, industry=industry,
                    status=UNKNOWN, valuation_percentile=None, rules=rows)

    risky = any(x in name.upper() for x in ST)
    add("st_name", _state(not risky, "行情名称命中风险词" if risky else "名称无风险词"))
    dps, pr = e.get("dps"), price
    if finite_number(dps) and finite_number(pr) and pr > 0 and dps >= 0:
        y = dps / pr
        if y > .08:
            add("股息率", _state(False, f"股息率 {y:.2%} 超过 8%，需强审查"))
            add("yield_guard", _state(False, "触发高股息强审查"))
        elif .03 <= y <= .06:
            add("股息率", _state(True, f"股息率 {y:.2%} 在 3%—6% 研究区间"))
            add("yield_guard", _state(True, "未触发高股息强审查"))
        else:
            add("股息率", _state(None, f"股息率 {y:.2%} 在区间外，需复核"))
            add("yield_guard", _state(None, "股息率区间外，需复核"))
    else:
        add("股息率", _state(None, "缺少预计年现金分红或有效行情价"))
        add("yield_guard", _state(None, "缺少预计年现金分红或有效行情价"))

    for metric, field in RULE_FIELDS.items():
        if field in ("dps", "valuation_percentile"):
            continue
        v = e.get(field)
        if v is None:
            add(metric, _state(None, "缺少经核对的证据"))
        elif field == "dividend_years":
            if not isinstance(v, list) or any(type(y) is not int or y < 1900 or y >= day.year for y in v) or len(set(v)) != len(v):
                add(metric, _state(None, "分红年份格式、重复或时点无效"))
            else:
                last_complete = day.year - (1 if day.month >= 7 else 2)
                required = set(range(last_complete - 4, last_complete + 1))
                add(metric, _state(True if required.issubset(v) else None,
                                   "最近五个已完成观察年度连续覆盖" if required.issubset(v) else "最近五个完整观察年度证据不足"))
        elif field == "payout_ratio":
            add(metric, _state(.3 <= v <= .8, f"支付率 {v:.2%}") if finite_number(v) else _state(None, "支付率无效"))
        elif finance and field in ("fcf_covers_dividend", "debt_ok"):
            add(metric, _state(None, "金融行业需专项复核"))
        else:
            add(metric, _state(v, "输入布尔证据满足" if v else "输入布尔证据不满足") if type(v) is bool else _state(None, "证据必须为明确布尔值"))

    pct = valuation.get(code)
    if not finite_number(pct) or not 0 <= pct <= 1:
        add("估值", _state(None, "无合格估值经验分位"))
    elif pct <= .5:
        add("估值", _state(True, f"经验分位 {pct:.2f}，仅对先前观测"))
    else:
        add("估值", _state(None, f"经验分位 {pct:.2f}，需人工复核；不是买入信号"))

    if any(r["status"] == NO for r in rows):
        status = NO
    elif any(r["status"] == UNKNOWN for r in rows):
        status = UNKNOWN
    else:
        status = UNKNOWN
        add("独立证据核验", _state(None, "原始证据尚未通过 candidate_gate 核验"))
    return dict(code=code, name=name, kind=kind, industry=industry, status=status,
                valuation_percentile=pct, rules=rows)


def build(universe_data, market, bao_probe=None, evidence=None, day=None):
    if not isinstance(universe_data, dict) or universe_data.get("schema") != universe.SCHEMA:
        fail("unexpected research universe")
    universe.validate(universe_data)
    if not isinstance(market, dict) or not isinstance(market.get("rows"), list):
        fail("unexpected market snapshot")
    day = day or dt.datetime.now(ZoneInfo("Asia/Shanghai")).date()
    evidence = (evidence or {}).get("stocks", {})
    board = valuation_board(bao_probe, day) if bao_probe else []
    pct = {}
    for r in board:
        if r["metric"] == "pe" and r["status"] == "computed":
            pct[r["code"]] = r["percentile"]
    quotes = {}
    for r in market["rows"]:
        k = (r["kind"], r["code"])
        if k in quotes:
            fail("duplicate market quote")
        quotes[k] = r
    # Sample and legacy quotes do not establish a verified closing session.
    fresh = market.get("quote_date_verified") is True and market.get("quote_date") == day.isoformat() and market.get("mode") == "live"
    rows = []
    for kind, targets in (("stock", universe_data["stocks"]), ("etf", universe_data["etfs"])):
        for target in targets:
            q = quotes.get((kind, target["code"]))
            name = q["name"] if q else target["name"]
            industry = target.get("industry", "ETF" if kind == "etf" else "未登记")
            rows.append(check(target["code"], name, industry, q["price"] if q and fresh else None,
                              evidence, pct, kind, day))
    summary = {s: sum(r["status"] == s for r in rows) for s in (OK, NO, UNKNOWN)}
    return dict(
        schema=SCHEMA, asof=day.isoformat(), status="research_only",
        disclaimer="三态证据核对结果，不是买入名单、不排序、不评分、不产生买入指令。缺少证据一律记为待核，不以零值代替。",
        rule_table=rule_table(universe_data["screening_criteria"]),
        valuation_board=board, rows=rows, summary=summary,
        evidence_gaps=["报告期分红记录", "分红支付率与每股分红", "三年财务与资产负债表",
                       "自由现金流与行业地位", "估值历史分位仅覆盖 BaoStock 五只样本"],
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--market", type=Path, default=Path("data/market.json"))
    p.add_argument("--bao-probe", type=Path, help="accepted BaoStock probe for valuation percentiles")
    p.add_argument("--evidence", type=Path, help="optional manually reconciled evidence JSON")
    p.add_argument("--out", type=Path, help="write JSON here instead of stdout")
    a = p.parse_args()
    data = build(universe.load(), load_json(a.market),
                 load_json(a.bao_probe) if a.bao_probe else None,
                 load_json(a.evidence) if a.evidence else None)
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
        print(f'Wrote {len(data["rows"])} research targets: {a.out}')
    else:
        print(text)


if __name__ == "__main__":
    main()
