"""Build the versioned, script-free research page from the shared settlement snapshot."""
import argparse
from decimal import Decimal
from math import isfinite
from html import escape
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/settlement_research_snapshot.json"
HISTORY = ROOT / "data/historical_research_snapshot_2026-12-17.json"
OUTPUT = ROOT / "research-summary-2026-12-17.html"
EXPECTED = [
    ("verified-1109", "verified_short_window", "verified_short_window", "2026-06-30", 1109,
     "已核较短窗口", "仅覆盖本表区间，不是五年。"),
    ("provisional-1212", "provisional", "provisional_five_year_window", "2026-11-30", 1212,
     "五年暂行试算", "按同一组输入独立逐日对账一致；分红与份额变动仍有官方证据缺口，不是正式五年验收。")
]

def validate(s):
    if s.get("schema") != "dpm-settlement-research/1" or s.get("model") != "payout_date_self_reinvestment":
        raise ValueError("Unexpected settlement snapshot schema/model")
    if len(s["reports"]) != len(EXPECTED):
        raise ValueError("Unexpected report count")
    for r, expected in zip(s["reports"], EXPECTED):
        rid, status, scope, end, sessions, _, _ = expected
        if (r["id"], r["status"], r["evidence"]["scope"], r["end"], r["sessions"]) != (rid, status, scope, end, sessions):
            raise ValueError("Unexpected window or evidence status")
        if (r["start"], r["funds"], r["initial_capital"], r["allocation_policy"]) != (
            "2021-11-30", ["512890", "511010"], "10000.00", "initial_buy_and_hold"
        ):
            raise ValueError("Unexpected investment scope")
        if r["evidence"]["calculation"] != "fixed_published_summary" or r["evidence"]["complete_five_year"] is not False:
            raise ValueError("This page must not imply formal five-year acceptance")
        if not r["evidence"]["gaps"] or not all(isinstance(gap, str) for gap in r["evidence"]["gaps"]):
            raise ValueError("Missing limitations")
        if [c["equity_weight"] for c in r["scenarios"]] != [50, 70]:
            raise ValueError("Unexpected allocation scenarios")
        for c in r["scenarios"]:
            for key in ("keep_cash", "self_reinvest"):
                metric = c[key]
                if not (0 < Decimal(metric["ending_value"]) < 10**8 and
                        0 <= Decimal(metric["max_drawdown_percent"]) <= 100):
                    raise ValueError("Metric outside report bounds")

def render(s, history):
    validate(s)
    report_html = []
    for r, (_, _, _, _, _, title, status) in zip(s["reports"], EXPECTED):
        scenarios = []
        for c in r["scenarios"]:
            w = c["equity_weight"]
            cards = []
            for key, label in (("keep_cash", "股息留现金"), ("self_reinvest", "到账后模拟自行买入")):
                value = Decimal(c[key]["ending_value"])
                drawdown = Decimal(c[key]["max_drawdown_percent"])
                cards.append(f'<div class="metric"><span>{label}</span><strong>¥{value:,.2f}</strong><small>日度最大回撤 {drawdown:.4f}%</small></div>')
            scenarios.append(f'<div class="scenario"><h4>{w}% 权益 / {100-w}% 国债</h4><div class="metrics">{"".join(cards)}</div></div>')
        gaps = "".join(f"<li>{escape(line)}</li>" for line in r["evidence"]["gaps"])
        label = "class=\"status provisional\"" if r["id"] == "provisional-1212" else "class=\"status\""
        report_html.append(f'''<article class="window" id="{r["id"]}">
<h3><span {label}>{title}</span></h3><p><time datetime="{r["start"]}">{r["start"]}</time> 至 <time datetime="{r["end"]}">{r["end"]}</time> · 两只基金各 {r["sessions"]:,} 个对齐交易日</p>
<p>{status}</p><div class="windows">{"".join(scenarios)}</div><details><summary>证据与未覆盖范围</summary><ul>{gaps}</ul></details>
</article>''')
    return TOP + "\n".join(report_html) + BOTTOM.replace("<!-- MONTHLY_RESULTS -->", monthly_table(history)).replace("<!-- DAILY_RESULTS -->", daily_table(history))


POLICIES = {"fixed":"固定比例","gap":"新增资金补缺口","annual":"每年一月再平衡","monthly":"每月再平衡","threshold":"偏离超 5 个百分点才再平衡"}
ALLOCATIONS = {"red":"100/0/0","70_30":"70/0/30","50_20_30":"50/20/30","50_50":"50/0/50"}
CANDIDATES = {"159399","510880","515080","515100","515450","563020"}
CASES = {f"{c}_{w}" for c in CANDIDATES for w in ("0","0.3","0.5")} | {"mixed_70_30","broad_70_30","legacy_70_30"}

def history_section(h, name):
    if h.get("schema") != "dpm-historical-research/1":
        raise ValueError("Unexpected historical snapshot schema")
    src = h[name]
    job = {"monthly":"49520364824/job/152457951757","daily":"49690859976/job/153063917561"}[name]
    if src["status"] != "published_provisional_run" or src["run_url"] != f"https://github.com/chenmu2024/Dividend-Portfolio-Manager/actions/runs/{job}":
        raise ValueError("Unexpected historical snapshot provenance")
    return src["report"], src["run_url"]

def table(caption, heads, rows):
    def row(values):
        return "<tr>" + "".join(
            f'<th scope="row">{escape(str(v))}</th>' if i == 0 else f"<td>{escape(str(v))}</td>"
            for i, v in enumerate(values)
        ) + "</tr>"
    return (f'<div class="table-scroll" role="region" aria-label="{escape(caption)}，可横向滚动" tabindex="0"><table>'
            f"<caption>{escape(caption)}</caption><thead><tr>"
            + "".join(f'<th scope="col">{escape(h)}</th>' for h in heads) + "</tr></thead><tbody>"
            + "".join(row(v) for v in rows) + "</tbody></table></div>")

def pct(n):
    if not isinstance(n, (int, float)) or isinstance(n, bool) or not isfinite(n):
        raise ValueError("Missing historical percentage")
    return f"{n*100:.2f}%"

def money(n):
    if not isinstance(n, (int,float)) or isinstance(n,bool) or not isfinite(n):
        raise ValueError("Missing historical amount")
    return f"¥{n:,.2f}"

def monthly_table(h):
    d, url = history_section(h, "monthly")
    lookup = {(r["allocation"],r["policy"]) for r in d["strategies"]}
    if (d["status"],d["start"],d["end"],d["months"], d["monthly_contribution"],d["initial"],d["cash_flow"]) != (
        "provisional_strategy_research","2019-01","2026-11",95,5000,0,"month_start"
    ) or len(d["strategies"]) != 20 or lookup != {(a,p) for a in ALLOCATIONS for p in POLICIES}:
        raise ValueError("Unexpected monthly research scope")
    for r in d["strategies"] + d["cost_sensitivity_70_30_annual"]:
        if r["invested"] != 475000 or r["month_end_max_drawdown"] > 0:
            raise ValueError("Unexpected monthly research units")
    if any(r["fee_rate"]!=0.001 for r in d["strategies"]) or sorted(x["fee_rate"] for x in d["cost_sensitivity_70_30_annual"]) != [0,0.001,0.003]:
        raise ValueError("Unexpected monthly fee assumptions")
    metrics=lambda r:[money(r["final_value"]),pct(r["annualized_time_weighted_return"]),pct(abs(r["month_end_max_drawdown"])),money(r["fees"])]
    main=table("95 个月 · 20 种策略的原作业结果",["权重","策略","期末金额","年化时间加权收益","月末最大回撤","模拟费用"],
               [[ALLOCATIONS[r["allocation"]],POLICIES[r["policy"]],*metrics(r)] for r in d["strategies"]])
    fee=table("70/30 · 每年一月再平衡成本敏感性",["比例费用","期末金额","年化时间加权收益","月末最大回撤","模拟费用"],
              [[f'{r["fee_rate"]*100:.1f}%',*metrics(r)] for r in d["cost_sensitivity_70_30_annual"]])
    return f'<details id="monthly-values"><summary>查看 20 种策略及 3 档成本（暂定历史结果）</summary>{main}{fee}</details><p><a href="{url}">95 个月原始 GitHub 作业记录</a></p>'

def daily_table(h):
    d, url = history_section(h, "daily")
    if (d["status"],d["start"],d["end"],d["issues"]) != (
        "provisional_portfolio_daily","2025-02-28","2026-11-30",{}
    ) or set(d["cases"]) != CASES:
        raise ValueError("Unexpected daily research scope")
    def cases():
        for c in d["cases"].values():
            w=c["weights"]
            if not w or abs(sum(w.values())-1)>1e-9 or min(w.values())<0 or not set(w) <= CANDIDATES|{"511010","510300","512890"}:
                raise ValueError("Invalid daily allocation")
            pair=[c["retain"],c["reinvest"]]
            if any(x["max_drawdown"]>0 or x["distributions_per_initial_capital"]<0 for x in pair):
                raise ValueError("Invalid daily results")
            label=" / ".join(f"{f} {p*100:.0f}%" for f,p in sorted(w.items()) if p)
            yield [label,*[v for x in pair for v in (pct(x["total_return"]),pct(abs(x["max_drawdown"])))]]
    content=table("21 组日度组合 · 两种处理的累计收益及日度最大回撤",["期初权重","保留现金累计收益","保留现金最大回撤","除息日再投累计收益","除息日再投最大回撤"],list(cases()))
    return f'<details id="daily-values"><summary>查看 21 组 × 2 的全部结果（暂定历史结果）</summary>{content}</details><p><a href="{url}">日度组合原始 GitHub 作业记录</a></p>'


TOP = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>ETF 研究摘要 · 2026-12-17 | 长期收息资产管理系统</title>
<style>
:root{color-scheme:light;--bg:#f2f5f1;--ink:#213733;--muted:#52655d;--accent:#145d4d;--rule:#d3dfd3;--paper:#fff;--warn:#6b4b14;font:16px/1.65 system-ui,"Microsoft YaHei",sans-serif}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink)}
.wrap{width:min(100% - 2rem,65rem);margin:auto}header{padding:2rem 0;background:#163c35;color:white}
header .wrap{display:grid;gap:.35rem}header a{color:#e4f4eb}h1,h2,h3,h4,p{margin-top:0}
h1{font-size:clamp(1.65rem,5vw,2.6rem);line-height:1.2;margin-bottom:.2rem}
h2{line-height:1.3;font-size:1.42rem}h3,h4{margin-bottom:.55rem}p{margin-bottom:.8rem}
.meta{color:#d2e7dc;margin:0}.eyebrow{letter-spacing:.08em;font-size:.82rem}
main{padding-block:1.4rem 2.5rem}section{background:var(--paper);border:1px solid var(--rule);border-radius:.65rem;padding:clamp(.8rem,3vw,1.5rem);margin-bottom:1rem}
nav{margin-bottom:1.2rem;padding:.2rem 0;display:flex;gap:.5rem 1.2rem;flex-wrap:wrap}a{color:var(--accent);text-underline-offset:3px}a:focus-visible,summary:focus-visible{outline:2px solid #bc781c;outline-offset:3px}
.window{border-top:1px solid var(--rule);padding:1rem 0 0;margin-top:1.2rem}.status{color:#145143;background:#e4f1e7;border-radius:.3rem;padding:.12rem .46rem;font-weight:700}.provisional{background:#fff0ce;color:var(--warn)}
.windows{display:grid;gap:.65rem;grid-template-columns:repeat(auto-fit,minmax(min(100%,24rem),1fr))}
.scenario{border:1px solid var(--rule);border-radius:.4rem;padding:.75rem;background:#f8faf7}
.metrics{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.55rem}
.metric{display:grid;align-content:start;gap:.14rem;min-width:0}.metric span,.metric small{font-size:.82rem;color:var(--muted)}.metric strong{font-variant-numeric:tabular-nums;font-size:clamp(.94rem,3vw,1.25rem);color:#194a3e}
details{margin:.65rem 0}summary{cursor:pointer;color:var(--accent)}ul{padding-left:1.15rem}.notice{border-left:3px solid #a77527;padding-left:.7rem;color:var(--warn)}
.table-scroll{overflow:auto;border:1px solid var(--rule);border-radius:.35rem;margin-bottom:.8rem}
table{width:100%;border-collapse:collapse;font-size:.88rem;line-height:1.4;font-variant-numeric:tabular-nums}
caption{text-align:left;font-weight:700;padding:.65rem}th,td{padding:.48rem .6rem;border-bottom:1px solid var(--rule);white-space:nowrap;text-align:right}
thead{background:#e9f1eb}th:first-child{text-align:left}tbody tr:nth-child(even){background:#f7faf7}
.table-scroll:focus-visible{outline:2px solid #bc781c;outline-offset:2px}
footer{padding-bottom:1.5rem;color:var(--muted)}code{word-break:break-word}
</style>
</head>
<body><header><div class="wrap"><a href="./index.html">返回长期收息资产管理系统</a><p class="meta eyebrow">只读研究档案 · 版本 2026-12-17 / 1</p><h1>ETF 研究摘要</h1><p class="meta">人民币净值模拟，不读取个人持仓或历史交易。</p></div></header>
<main class="wrap"><nav aria-label="研究摘要目录"><a href="#settlement">两只 ETF 到账日研究</a><a href="#monthly">三只 ETF 月度研究</a><a href="#daily">九只 ETF 日度研究</a></nav>
<section id="settlement"><h2>两只 ETF：按现金到账处理</h2>
<p>标的：512890（权益）和 511010（国债）。一次性投入 ¥10,000；按表内比例期初买入并持有，不定期再平衡，不追加本金。按单位净值估算，可模拟分数份额；除息日确认应收，发放日才成为现金。自行买入按到账日单位净值模拟，不是基金自动红利再投资或实际成交。</p>
<p>不计交易佣金、税费、交易价差或滑点。回撤按每日组合估值计算，不能与月末回撤直接比较。</p>
"""
BOTTOM = """
<p>9 月分红已核：511010 每份 ¥0.6204，2026-09-17 登记、09-18 除息、09-23 发放；已知 12 月事件不计入 11 月 30 日截止结果。<a href="https://st.gtfund.com//GSGG/2026/09/15/842733825427.PDF">基金管理人原公告</a>。</p>
</section>
<section id="monthly"><h2>三只 ETF：95 个月定投策略（V5.8）</h2>
<p><span class="status provisional">历史作业已运行 · 暂定结果</span> 2019-01 至 2026-11；前三只标的按 512890 / 510300 / 511010 的顺序。四组目标权重：100/0/0、70/0/30、50/20/30、50/0/50。</p>
<p>初始为 0；每月月初模拟投入 ¥5,000，合计 ¥475,000。比较固定比例、仅用新增资金补缺口、每年一月再平衡、每月再平衡、超过 5 个百分点偏离才再平衡。每组按成交额买卖各 0.1%；另在 70/30 年度再平衡条件下比较 0 / 0.1 / 0.3% 三种成本。</p>
<p>按含息净值总收益、现金流调整后的时间加权收益及月末回撤比较，不代表股息实际到账。不计最低佣金、税费、价差、滑点、现金到账延迟。采用供应商净值和经复核的历史现金及份额变动，未完成独立净值审计。</p>
<!-- MONTHLY_RESULTS -->
<p><a href="./docs/strategy-v58.md">月度研究说明</a> · <a href="https://github.com/chenmu2024/Dividend-Portfolio-Manager/blob/cc14d6965e9c28bed4d10581ab9508f35e5caa80/strategy_v58.py">固定版本计算源码</a></p>
</section>
<section id="daily"><h2>九只 ETF：21 组组合 × 2 种分红处理（V7.5）</h2>
<p><span class="status provisional">历史作业已运行 · 暂定结果</span> 原主分支固定区间 2025-02-28 至 2026-11-30，期初分配后不定期再平衡。共涉及 159399、510880、515080、515100、515450、563020、510300、511010 和 512890。</p>
<ul><li>六只候选权益 ETF 各比较三组：100% 权益，70% 权益 + 30% 国债，50% 权益 + 50% 国债，共 18 组。国债采用 511010。</li>
<li>另有三组：515450/563020/511010 = 49/21/30；510300/511010 = 70/30；512890/511010 = 70/30。</li></ul>
<p>每组比较保留现金与<strong>按除息日净值模拟再投</strong>，共 42 种场景。按单位净值及分数份额计算，不计交易费，不记录实际到账。不是本页双基金到账研究；原作业已输出全部 42 个情景，但没有完成历史数据官方全量核验。结果为组合期末累计收益，不是年化。</p>
<!-- DAILY_RESULTS -->
<p><a href="https://github.com/chenmu2024/Dividend-Portfolio-Manager/blob/cc14d6965e9c28bed4d10581ab9508f35e5caa80/portfolio_daily_v74.py">固定版本 CLI 源码</a></p>
</section>
<p class="notice">只读归档：不请求实时数据，不写入浏览器存储，不构成投资建议。</p></main>
<footer class="wrap">报告日期：<time datetime="2026-12-17">2026-12-17</time>。数据来源：共享现金到账汇总及 GitHub 历史作业的公开汇总；未重采行情或重算收益。</footer></body></html>
"""

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the versioned report page is stale")
    args = parser.parse_args()
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    history = json.loads(HISTORY.read_text(encoding="utf-8"))
    page = render(source, history)
    if args.check:
        if OUTPUT.read_text(encoding="utf-8") != page:
            raise SystemExit("Research summary page is stale.")
        print("Research summary is in sync.")
    else:
        OUTPUT.write_text(page, encoding="utf-8")

if __name__ == "__main__":
    main()
