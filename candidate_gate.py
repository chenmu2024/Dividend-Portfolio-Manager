"""Offline, evidence-gated screening. This module never submits or recommends trades."""
import argparse
from datetime import date, timedelta
from decimal import Decimal, ROUND_DOWN, localcontext
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlparse

SCHEMA = "candidate-gate/v1"
OK, NO, UNKNOWN = "通过", "未通过", "待核"


def obj(x):
    return x if isinstance(x, dict) else {}


def num(x, label, lo="0", hi="1000000000000000", strict=False):
    if isinstance(x, bool) or not isinstance(x, (Decimal, int, str)):
        raise ValueError(f"{label} 缺失或不是数值")
    s = str(x)
    if not re.fullmatch(r"-?(?:\d{1,16})(?:\.\d{1,12})?", s):
        raise ValueError(f"{label} 格式无效（需普通十进制，不接受 NaN、无限值或指数）")
    d = Decimal(s)
    if (d <= Decimal(lo) if strict else d < Decimal(lo)) or d > Decimal(hi):
        raise ValueError(f"{label} 超出有效范围")
    return d


def day(x, label):
    if not isinstance(x, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", x):
        raise ValueError(f"{label} 缺失或非 YYYY-MM-DD")
    try:
        return date.fromisoformat(x)
    except ValueError as exc:
        raise ValueError(f"{label} 日期无效") from exc


def prior_year_end(x):
    try:
        return x.replace(year=x.year-1)
    except ValueError:
        return x.replace(year=x.year-1, day=28)


def cutoff(policy, key):
    v = policy.get(key)
    limit = 10 if key in ("max_quote_age_days", "max_valuation_age_days") else 1826
    if type(v) is not int or not 0 <= v <= limit:
        raise ValueError(f"规则 {key} 须显式提供 0–{limit} 的整数天数")
    return v


def evidence(x, expected, review_as_of, max_age):
    field = obj(x)
    if field.get("verification") != "verified":
        raise ValueError("未附人工核对声明")
    if field.get("basis") != expected:
        raise ValueError("数据口径不匹配，需要 " + expected)
    observed = day(field.get("as_of"), "证据观察日")
    published = day(field.get("published_on"), "来源发布日期")
    if not observed <= published <= review_as_of:
        raise ValueError("观察、来源与核对日期相互冲突或包含事后数据")
    if (review_as_of - observed).days > max_age:
        raise ValueError("证据已过期")
    try:
        url = urlparse(field.get("source_url", ""))
        url_ok = url.scheme == "https" and bool(url.hostname) and not url.username and not url.password
    except (ValueError, TypeError, AttributeError):
        url_ok = False
    if not url_ok:
        raise ValueError("需可追溯的 HTTPS 来源")
    return field, observed, dict(as_of=observed.isoformat(), published_on=published.isoformat(), source_url=field["source_url"])


def gate(doc):
    with localcontext() as ctx:
        ctx.prec = 80
        return _gate(doc)


def _gate(doc):
    policy, c = obj(doc.get("policy")), obj(doc.get("candidate"))
    if doc.get("schema") != SCHEMA:
        raise ValueError(f"只接受 {SCHEMA} 输入")
    if "fixture_only" in doc and type(doc["fixture_only"]) is not bool:
        raise ValueError("fixture_only 只接受布尔值")
    synthetic = doc.get("fixture_only") is True
    review = day(doc.get("as_of"), "本次核对日")
    if "strict_price_session" in doc and type(doc["strict_price_session"]) is not bool:
        raise ValueError("strict_price_session 只接受布尔值")
    strict_session = doc.get("strict_price_session") is True
    supplied_session = doc.get("expected_price_session")
    session_info = {"strict":strict_session,"expected":None,"quote_observed":None,"status":"not_provided"}
    expected_session = None
    session_error = None
    if supplied_session is not None:
        try:
            expected_session = day(supplied_session, "要求的报价收盘交易日")
            if expected_session > review:
                raise ValueError("要求的收盘交易日晚于核对日")
            session_info["expected"] = expected_session.isoformat()
            session_info["status"] = "quote_unusable"
        except ValueError as exc:
            session_error = str(exc)
            session_info["status"] = "invalid_expected"
    elif strict_session:
        session_error = "严格档必须提供 expected_price_session；程序不猜交易日"
        session_info["status"] = "missing_for_strict"
    ticker = c.get("code")
    if not isinstance(ticker, str) or not re.fullmatch(r"\d{6}", ticker):
        raise ValueError("标的代码须为 6 位字符串")
    rows = []
    def report(key, status, reason, **data):
        rows.append(dict(rule=key, result=status, reason=reason, **data))
    def check(key, fn):
        try:
            result, reason, data = fn()
            report(key, OK if result else NO, reason, **data)
        except (ValueError, ArithmeticError) as exc:
            report(key, UNKNOWN, str(exc))
    def needed(key):
        if not c.get(key):
            raise ValueError(f"{key} 缺少可核证据")
        return c[key]
    def val(key, basis, age_rule, lo="0", hi="1000000000000000", strict=False):
        needed(key)
        f, observed, meta = evidence(needed(key), basis, review, cutoff(policy, age_rule))
        return num(f.get("value"), key, lo, hi, strict), observed, meta

    security = c.get("type")
    industry = c.get("industry") if security == "stock" else None
    if security not in ("etf", "stock") or security == "stock" and industry not in ("non_financial", "bank"):
        report("eligibility", UNKNOWN, "仅支持 ETF、非金融个股和银行；其他金融类需独立规则")
    elif security == "etf" and c.get("industry") not in (None, ""):
        report("eligibility", UNKNOWN, "ETF 不应填写个股行业口径")
    else:
        report("eligibility", OK, "证券类型与规则分流匹配")
    quote = {}
    def test_quote():
        if session_error is not None:
            raise ValueError(session_error)
        p, obs, m = val("quote", "exchange_close_cny_per_share", "max_quote_age_days", strict=True)
        session_info["quote_observed"] = obs.isoformat()
        if expected_session is not None:
            if obs != expected_session:
                session_info["status"] = "mismatch"
                raise ValueError(f"报价观察日 {obs} 不等于给定的收盘交易日 {expected_session}")
            session_info["status"] = "matched"
        quote.update(p=p, obs=obs)
        return True, "时效与交易所收盘价口径满足所填规则；非实时报价", {**m,"value_cny":str(p)}
    check("quote", test_quote)
    distribution = {}
    def test_distribution():
        f, observed, m = evidence(needed("dividend"),"gross_cash_paid_per_share_trailing_12m",review,cutoff(policy,"max_dividend_age_days"))
        start, end = day(f.get("start"), "分配期间起日"), day(f.get("end"), "分配期间止日")
        if observed != end or start != prior_year_end(end)+timedelta(days=1):
            raise ValueError("需要连续整 12 个月已发放汇总，不能用年内、预计或部分窗口")
        if f.get("coverage_complete") is not True or f.get("only_implemented") is not True:
            raise ValueError("未确认覆盖整段或未剔除仅公告、尚未实施的分配")
        if not quote:
            raise ValueError("尚无可比较价格，不判定每股/份分配的单位基础")
        if f.get("same_share_basis") is not True or day(f.get("share_basis_as_of"), "份额口径日期") != quote["obs"]:
            raise ValueError("拆分/合并前后的单位口径未对齐到报价日")
        amount = num(f.get("value"), "过去12个月已发每股/份现金")
        distribution["cash"] = amount
        floor = num(policy.get("min_cash_paid_cny_per_share"), "规则最低已发每股/份现金", strict=True)
        return amount >= floor, "所核已发分配达到最低门槛" if amount >= floor else "所核已发分配低于最低门槛", {**m,"coverage":[start.isoformat(),end.isoformat()],"value_cny_per_share":str(amount),"minimum_cny_per_share":str(floor)}
    check("cash_distribution",test_distribution)
    def test_yield():
        target = num(policy.get("target_history_cash_yield"),"规则目标历史现金率（小数）","0","1",strict=True)
        if not quote or "cash" not in distribution:
            raise ValueError("只有时效合格报价和可比较的已发分配才能算参考阈值")
        cash = distribution["cash"]
        p = quote["p"]
        met = cash >= p*target
        return met, "达到所填历史现金率条件（非未来收益或合理价格）" if met else "低于所填历史现金率条件（非未来收益或合理价格）", {
            "cash_yield_ratio":str((cash/p).quantize(Decimal(".000001"),rounding=ROUND_DOWN)),
            "target_history_cash_yield_ratio":str(target),
            "max_reference_price_cny":str((cash/target).quantize(Decimal(".0001"),rounding=ROUND_DOWN)),
            "threshold_presentation":"仅显示向下截断至四位小数；判定不按显示值四舍五入"}
    check("historical_cash_yield_reference",test_yield)

    def financials():
        f, observed, m = evidence(needed("financials"),"consolidated_audited_annual",review,cutoff(policy,"max_financial_age_days"))
        if observed.month != 12 or observed.day != 31:
            raise ValueError("当前仅检查自然年审计年报（观察日为财年末）")
        return f,m
    if security == "etf":
        def etf_scale():
            v,_,m=val("etf_scale","fund_net_assets_cny","max_etf_scale_age_days",strict=True)
            floor=num(policy.get("min_etf_scale_cny"),"规则 ETF 最低基金净资产",strict=True)
            return v>=floor,"ETF按所填规模条件核对，不使用企业 PE/PB、利润和经营现金流",{**m,"value_cny":str(v),"minimum_cny":str(floor)}
        check("etf_size",etf_scale)
        if policy.get("valuation_method") not in (None,""):
            report("valuation_applicability",UNKNOWN,"ETF 不应用企业 PE/PB 或未经定义的指数估值模型")
    elif security == "stock" and industry == "non_financial":
        def stock_quality():
            f,m=financials()
            profit=num(f.get("net_profit_cny"),"最新审计年报归母净利润","-1000000000000000")
            ocf=num(f.get("operating_cash_flow_cny"),"最新审计年报经营现金流","-1000000000000000")
            debt=num(f.get("liabilities_to_assets"),"最新审计年报资产负债率","0","3")
            limit=num(policy.get("max_liabilities_to_assets"),"规则企业资产负债率上限","0","1",strict=True)
            return profit>0 and ocf>0 and debt<=limit,"非金融企业：归母净利润、经营现金流为正，并检视所填资产负债率上限",{
                **m,"positive_net_profit":profit>0,"positive_operating_cash_flow":ocf>0,"liabilities_to_assets":str(debt),"max_liabilities_to_assets":str(limit)}
        check("stock_quality",stock_quality)
    elif security == "stock" and industry == "bank":
        def bank_quality():
            f,m=financials()
            cet1=num(f.get("cet1_ratio"),"最新审计年报核心一级资本充足率","0","1")
            npl=num(f.get("npl_ratio"),"最新审计年报不良率","0","1")
            min_cet1=num(policy.get("min_cet1_ratio"),"规则 CET1 下限","0","1",strict=True)
            max_npl=num(policy.get("max_npl_ratio"),"规则不良率上限","0","1",strict=True)
            return cet1>=min_cet1 and npl<=max_npl,"银行单独核设定的资本与不良率，不套用企业经营现金流；阈值不是监管标准",{
                **m,"cet1_ratio":str(cet1),"min_cet1_ratio":str(min_cet1),"npl_ratio":str(npl),"max_npl_ratio":str(max_npl)}
        check("bank_quality",bank_quality)

    if security == "stock" and industry in ("non_financial","bank"):
        def stock_valuation():
            method=policy.get("valuation_method")
            if method not in ("pe_ttm","pb_latest_report") or industry=="bank" and method!="pb_latest_report":
                raise ValueError("需要适用的显式估值规则：非金融 PE(TTM) 或 PB；银行本版仅 PB，历史分位模型未启用")
            v,observed,m=val("valuation",method,"max_valuation_age_days",strict=True)
            if not quote or observed != quote["obs"]:
                raise ValueError("估值观察日必须与有效报价日相同")
            cap=num(policy.get("max_valuation_multiple"),"规则估值倍数上限",strict=True)
            return v<=cap,"所填估值倍数上限；不代表合理估值", {**m,"basis":method,"observed_multiple":str(v),"maximum_multiple":str(cap)}
        check("stock_valuation",stock_valuation)

    if policy.get("historical_percentile_model") not in (None,False):
        report("historical_percentile_model",UNKNOWN,"历史估值分位暂未启用；先提供用户定义的样本来源、范围和披露日口径，再独立验证。")
    outcome = ("资料不足" if any(r["result"]==UNKNOWN for r in rows) else
               "观察" if any(r["result"]==NO for r in rows) else "条件满足")
    session_info["source"] = "caller_supplied_not_verified_by_program" if supplied_session is not None else None
    session_info["daily_review_eligible"] = strict_session and session_info["status"]=="matched" and not synthetic and outcome!="资料不足"
    return dict(schema=SCHEMA, mode="synthetic_fixture" if synthetic else "user_attested_evidence",
      as_of=review.isoformat(), code=ticker, result=outcome, price_session=session_info,
      rules=rows, caveat=("合成示例，不适用于真实标的。" if synthetic else "")+"仅按输入证据及自设条件作离线核对，无交易信号、不生成订单或推荐；verified 由录入者声明，程序不验证网页真伪。")


def unique_pairs(pairs):
    result = {}
    for key,value in pairs:
        if key in result:
            raise ValueError(f"重复字段：{key}")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"不接受非有限值：{value}")


def main(argv=None):
    parser=argparse.ArgumentParser(description="股息候选证据核对（离线，不产生交易指令）")
    parser.add_argument("input", type=Path, help="手填/核验 JSON；不要放入实际持仓或账户信息")
    args=parser.parse_args(argv)
    try:
        if args.input.stat().st_size > 100000:
            raise ValueError("输入上限 100KB")
        data=json.loads(args.input.read_text(encoding="utf-8"),parse_float=Decimal, parse_constant=reject_constant, object_pairs_hook=unique_pairs)
        answer=gate(obj(data))
    except (OSError,ValueError, RecursionError) as exc:
        print(f"无法核对：{exc}",file=sys.stderr)
        return 2
    print(json.dumps(answer,ensure_ascii=False,indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
