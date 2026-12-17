"""Explain limited A-share evidence coverage at a point in time; never score or rank."""
import argparse
import datetime as dt
import json
import math
from pathlib import Path

# These are the documented bank samples, not an industry-classification service.
BANK_SAMPLES = {"sh.601398", "sh.600036"}


def valid(x):
    return not isinstance(x, bool) and isinstance(x, (int, float)) and math.isfinite(x)


def date(s):
    if not isinstance(s, str):
        raise ValueError("missing date")
    d = dt.date.fromisoformat(s)
    if d.isoformat() != s:
        raise ValueError("invalid date")
    return d


def keyed(rows):
    out = {}
    for row in rows:
        c = row["code"]
        if not isinstance(c, str) or not c or c in out:
            raise ValueError("invalid/duplicate code")
        out[c] = row
    return out


def metric_status(row, field, available):
    if not available:
        return "after_cutoff"
    value = row.get(field)
    if not valid(value):
        return "missing"
    if value <= 0:
        return "nonpositive_not_comparable"
    rank = row.get(field + "_percentile")
    if not valid(rank) or not 0 <= rank <= 1:
        return "ratio_observed_history_pending"
    return "provider_observed_not_independently_verified"


def dated_values(record, year, collected, cutoff):
    if record is None:
        return {}
    publication = date(record["pub_date"])
    if publication > collected or record["stat_date"] != f"{year}-12-31":
        raise ValueError("invalid report date")
    return record["values"] if publication < cutoff else {}


def financial_evidence(stock, ordered, source_years, collected, cutoff, row):
    profit_years, ratio_years, leverage_years, operating_ratio_years = {}, [], [], []
    withheld = []
    seen = set()
    for record in stock["financials"]:
        year = record["year"]
        if type(year) is not int or year not in source_years or year in seen:
            raise ValueError("duplicate or unexpected financial year")
        seen.add(year)
        values = [dated_values(record.get(k), year, collected, cutoff) for k in ("profit", "balance", "cashflow")]
        if year not in ordered:
            continue
        if any(f is not None and date(f["pub_date"]) >= cutoff
               for f in (record.get("profit"), record.get("balance"), record.get("cashflow"))):
            withheld.append(year)
        profit, balance, cash = values
        p = profit.get("netProfit")
        if valid(p):
            profit_years[year] = p
        if valid(profit.get("roeAvg")):
            ratio_years.append(year)
        if valid(balance.get("liabilityToAsset")):
            leverage_years.append(year)
        if valid(cash.get("CFOToOR")):
            operating_ratio_years.append(year)
        if all(valid(profit.get(k)) for k in ("netProfit", "roeAvg", "epsTTM")) and (
            year in leverage_years and year in operating_ratio_years
        ):
            row["financial_years"].append(year)
    row["financial_years"].sort()
    row["positive_profit_years"] = sorted(y for y, p in profit_years.items() if p > 0)
    row["financial_observed"] = len(row["financial_years"]) == len(ordered)
    missing_profit = sorted(set(ordered) - profit_years.keys())
    nonpositive = sorted(y for y, p in profit_years.items() if p <= 0)
    if nonpositive:
        comparison = "nonpositive_profit_not_growth_comparable"
    elif missing_profit:
        comparison = "missing_profit_observations"
    else:
        comparison = "accounting_basis_not_independently_verified"
    if withheld:
        row["missing"].append("财报在截点同日或之后，未计入（无时间戳）")
    if not row["financial_observed"]:
        row["missing"].append("近三年财务字段不全")
    if nonpositive:
        row["missing"].append("有非正盈利年度，不计算低基数增长率")
    return {
        "profitability": {
            "positive_years": row["positive_profit_years"],
            "nonpositive_years": nonpositive,
            "missing_years": missing_profit,
            "growth_status": comparison,
            "publication_not_before_cutoff_years": sorted(withheld),
        },
        "financial_stability": {
            "roe_observed_years": sorted(ratio_years),
            "leverage_observed_years": sorted(leverage_years),
            "operating_cash_ratio_observed_years": sorted(operating_ratio_years),
            "free_cash_flow": "missing_cash_amount_and_capital_expenditure",
            "bank_regulatory_check": "required_missing" if row["code"] in BANK_SAMPLES else "not_assessed",
            "conclusion": "pending_independent_review",
        },
    }


def dividend_evidence(stock, ordered, source_years, collected, cutoff, row):
    groups, events = set(), set()
    observed_years, known_special_years = set(), set()
    unclassified, excluded = 0, 0
    for group in stock["dividends"]:
        year = group["operate_year"]
        values = group["same_year_paid_events"]
        if type(year) is not int or year not in source_years or year in groups:
            raise ValueError("duplicate or unexpected dividend group")
        groups.add(year)
        if group.get("issue"):
            if values:
                raise ValueError("Unresolved group contains accepted events")
            row["missing"].append("分红事件冲突：" + str(year))
        for event in values:
            pay = date(event["pay_date"])
            ex = date(event["ex_date"]) if event.get("ex_date") is not None else None
            key = (pay, ex)
            cash = event.get("cash_per_share_before_tax")
            if pay > collected or pay.year != year or (ex is not None and ex > pay) or key in events or (
                not valid(cash) or cash <= 0
            ):
                raise ValueError("invalid cash event")
            events.add(key)
            if pay >= cutoff:
                excluded += 1
                continue
            if year not in ordered:
                continue
            row["observed_cash_events"] += 1
            observed_years.add(year)
            # Provider rows do not give independently verified recurring-distribution classification.
            if event.get("distribution_kind") == "special":
                known_special_years.add(year)
            else:
                unclassified += 1
    row["dividend_observed"] = bool(row["observed_cash_events"])
    if not row["dividend_observed"]:
        row["missing"].append("没有截点内的已观察到账事件（不等于零分红）")
    if excluded:
        row["missing"].append("分红发放在截点同日或之后，未计入（无时间戳）")
    return {
        "observed_payment_years": sorted(observed_years),
        "missing_payment_years": sorted(set(ordered) - observed_years),
        "special_labeled_years": sorted(known_special_years),
        "unclassified_event_count": unclassified,
        "excluded_not_before_cutoff_count": excluded,
        "regular_continuity": "not_verified",
        "coverage_basis": "same_year_operate_and_pay_probe_not_complete_payment_or_fiscal_year",
        "share_adjustment_and_payout_ratio": "not_verified",
    }


def report(valuations, financial=None, *, as_of=None):
    if valuations.get("status") != "research_probe_only" or not valuations.get("source", "").startswith("BaoStock "):
        raise ValueError("expected valuation probe report")
    fs, source_years, collected = {}, [], None
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
    requested = date(as_of) if as_of is not None else None
    if requested is not None and requested > today:
        raise ValueError("cutoff is in the future")
    if financial is not None:
        if financial.get("status") != "probe_only" or financial.get("source") != "BaoStock":
            raise ValueError("expected financial probe")
        collected = date(financial["fetched_date"])
        source_years = financial["report_years"]
        if collected > today or source_years != list(range(collected.year - 3, collected.year)):
            raise ValueError("unexpected report years or collection date")
        fs = keyed(financial["rows"])

    out = []
    for code, v in sorted(keyed(valuations["rows"]).items()):
        observed_on = date(v["date"])
        if observed_on > today:
            raise ValueError("valuation date is in the future")
        cutoff = min(requested, observed_on) if requested is not None else observed_on
        ordered = list(range(cutoff.year - 3, cutoff.year))
        metrics = {key: metric_status(v, key, observed_on <= cutoff) for key in ("pe_ttm", "pb_mrq")}
        valuation_ok = all(value == "provider_observed_not_independently_verified" for value in metrics.values())
        row = {"code": code, "valuation_date": observed_on.isoformat(), "valuation_observed": valuation_ok,
               "financial_observed": False, "dividend_observed": False, "financial_years": [],
               "positive_profit_years": [], "observed_cash_events": 0, "score": None, "status": "待核查",
               "missing": ["完整复权每股分红历史及支付率", "完整现金流金额及资本开支", "独立来源核对"]}
        if not valuation_ok:
            row["missing"].append("有效历史估值")
        if observed_on > cutoff:
            row["missing"].append("估值晚于截点，未计入")
        present = code in fs
        stock = fs[code] if present else {"financials": [], "dividends": []}
        evidence = financial_evidence(stock, ordered, source_years, collected, cutoff, row)
        evidence["dividend_continuity"] = dividend_evidence(stock, ordered, source_years, collected, cutoff, row)
        if code in BANK_SAMPLES:
            row["missing"].append("银行监管指标专项核查")
        if not present:
            row["missing"] += ["近三年完整财务记录", "现金分红事件"]
        row["evidence"] = {"cutoff": cutoff.isoformat(), "years_considered": ordered,
                           "financial_probe_collected_on": collected.isoformat() if present else None,
                           "classification": "limited_provider_observations_not_independently_verified",
                           "valuation": metrics, **evidence}
        out.append(row)
    return {"status": "coverage_report_only", "source": valuations["source"], "scope": "有限样本，非全市场筛选",
            "sample_count": len(out), "valuation_observed_count": sum(r["valuation_observed"] for r in out),
            "financial_observed_count": sum(r["financial_observed"] for r in out),
            "dividend_observed_count": sum(r["dividend_observed"] for r in out),
            "eligible_for_scoring": 0, "rows": out}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("valuation", type=Path)
    p.add_argument("--financial", type=Path)
    p.add_argument("--as-of", help="latest date allowed in the evidence (YYYY-MM-DD)")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    try:
        v = json.loads(a.valuation.read_text(encoding="utf-8"))
        f = json.loads(a.financial.read_text(encoding="utf-8")) if a.financial else None
        data = report(v, f, as_of=a.as_of)
        result = json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        p.exit(1, f"Research coverage unavailable: {exc}\n")
    if a.out:
        a.out.write_text(result, encoding="utf-8")
    print(result)


if __name__ == "__main__":
    main()
