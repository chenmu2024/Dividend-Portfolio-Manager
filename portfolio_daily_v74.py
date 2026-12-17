"""Fixed-window NAV portfolio research, fractional units, no execution costs."""
import argparse,json,math,sys
from datetime import date
from pathlib import Path
from candidate_daily_v64 import evaluate,START,END,iso,records
def simulate(series,weights,events,reinvest):
    if set(series)!=set(weights) or abs(sum(weights.values())-1)>1e-9 or any(w<0 for w in weights.values()):raise ValueError('Invalid allocation')
    days=sorted(next(iter(series.values())))
    if any(sorted(v)!=days for v in series.values()):raise ValueError('Calendar mismatch')
    units={c:weights[c]/series[c][days[0]] for c in weights}
    cash=0.;distributions=0.;peak=1.;dd=0.
    for d in days[1:]:
        for c in units:
            paid=units[c]*events[c].get(d,0)
            distributions+=paid
            if reinvest:units[c]+=paid/series[c][d]
            else:cash+=paid
        value=cash+sum(units[c]*series[c][d] for c in units)
        peak=max(peak,value);dd=min(dd,value/peak-1)
    return dict(total_return=value-1,max_drawdown=dd,distributions_per_initial_capital=distributions,cash_retained=cash)
def research_report(start,end,cases,issues):
    """Metadata for V7.5's ex-date research; no change to calculations."""
    return dict(
        status='provisional_portfolio_daily',start=str(start),end=str(end),
        methodology=dict(
            coverage_label=(
                'Fixed research window; not a verified five-year backtest.'
                if (start,end)==(START,END) else
                'Selected research window; not a verified five-year backtest.'),
            allocation_policy='Initial allocation weights only; buy and hold without periodic rebalancing.',
            value_basis='Unadjusted unit NAV; not cumulative NAV or trade fills.',
            cash_timing='Model credits cash on ex-date, not payment date.',
            reinvestment='Model buys fractional units on ex-date; not fund automatic reinvestment.',
            fees='No investor trading costs modelled; no separate fund-fee deduction.'),
        evidence=dict(
            status='provisional',
            verified_five_year=False,
            exchange_session_coverage='unverified_by_export',
            official_distribution_coverage='unverified_by_export',
            official_share_action_coverage='unverified_by_export'),
        cases=cases,issues=issues)
def parse_window(argv=None):
    def exact_date(value):
        try:
            result=date.fromisoformat(value)
        except ValueError:
            raise argparse.ArgumentTypeError('expected a real date in YYYY-MM-DD') from None
        if result.isoformat()!=value:
            raise argparse.ArgumentTypeError('expected a real date in YYYY-MM-DD')
        return result
    parser=argparse.ArgumentParser(description='Provisional ex-date NAV portfolio research',
        epilog='Separate settlement-date modes: --settlement-snapshot {1109,1212} or --settlement-replay-1109 PRIVATE_DIRECTORY.')
    parser.add_argument('--start',type=exact_date,help='start on a NAV observation date (YYYY-MM-DD)')
    parser.add_argument('--end',type=exact_date,help='end on a later NAV observation date (YYYY-MM-DD)')
    options=parser.parse_args(argv)
    if options.start is None and options.end is None:return START,END
    if options.start is None or options.end is None:parser.error('--start and --end must be supplied together')
    if not START<=options.start<options.end<=END:
        parser.error(f'require {START} <= start < end <= {END}; outside the bounded research data window')
    if options.start.weekday()>=5 or options.end.weekday()>=5:
        parser.error('start and end must not be weekends; no dates are shifted automatically')
    return options.start,options.end

def main(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    if any(arg.startswith('--settlement-') for arg in args):
        from settlement_research import main as settlement_main
        return settlement_main(args)
    start,end=parse_window(args)
    import akshare as ak
    root=Path(__file__).parent
    f=json.loads((root/'data/cash_candidates_v60.json').read_text())['funds']
    reviewed=json.loads((root/'data/reviewed_etf_cash.json').read_text())['funds']
    ev={c:{iso(d):v for d,v in x['events']} for c,x in f.items()}
    for c,x in reviewed.items():ev[c]={iso(e['ex_date']):e['cash_per_unit'] for e in x['events']}
    series={};issues={}
    for c in ev:
        try:
            rows=records(ak.fund_open_fund_info_em(symbol=c,indicator='单位净值走势'),['净值日期','单位净值','日增长率'])
            evaluate(rows,ev[c],start=start,end=end)
            series[c]={iso(r['净值日期']):float(r['单位净值']) for r in rows if start<=iso(r['净值日期'])<=end}
        except Exception as e:issues[c]=str(e)
    cases={}
    for c in f:
        for bond in (0,.3,.5):
            w={c:1-bond}
            if bond:w['511010']=bond
            cases[c+'_'+str(bond)]=w
    cases['mixed_70_30']={'515450':.49,'563020':.21,'511010':.3}
    cases['broad_70_30']={'510300':.7,'511010':.3}
    cases['legacy_70_30']={'512890':.7,'511010':.3}
    out={}
    for name,w in cases.items():
        try:
            ss={c:series[c] for c in w}
            out[name]=dict(weights=w,reinvest=simulate(ss,w,ev,True),retain=simulate(ss,w,ev,False))
        except Exception as e:issues[name]=str(e)
    print(json.dumps(research_report(start,end,out,issues),allow_nan=False))
    if issues:raise SystemExit(1)
if __name__=='__main__':main()
