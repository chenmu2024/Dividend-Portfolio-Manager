"""Same-window daily NAV reconciliation; reject unexplained actions."""
import json,datetime as dt,math
from pathlib import Path
from etf_nav_probe import records,iso,num
START=dt.date(2025,2,28)
END=dt.date(2026,11,30)
def evaluate(rows,events,*,start=START,end=END):
    if not START<=start<end<=END:raise ValueError('Invalid research window')
    minimum=350 if (start,end)==(START,END) else 2
    data={}
    for r in rows:
        d=iso(r['净值日期'])
        if not start<=d<=end:continue
        n=num(r['单位净值']);g=num(r['日增长率'])
        if d in data or n is None or n<=0:raise ValueError('Invalid NAV')
        data[d]=(n,g)
    days=sorted(data)
    if not days or days[0]!=start or days[-1]!=end or len(days)<minimum:
        raise ValueError('Incomplete window' if (start,end)==(START,END) else
                         'Incomplete window: exact start and end NAV observations required')
    if any(d not in data for d in events if start<d<=end):raise ValueError('Missing ex-date')
    wealth=peak=1.;dd=0.;cash=0.
    for a,b in zip(days,days[1:]):
        if (b-a).days>16:raise ValueError('NAV gap')
        n,g=data[b];div=events.get(b,0)
        r=(n+div)/data[a][0]-1
        if g is None or abs(r-g/100)>.0012:raise ValueError('Unreconciled return '+str(b))
        wealth*=1+r;peak=max(peak,wealth);dd=min(dd,wealth/peak-1);cash+=div
    return dict(observations=len(days),total_return=wealth-1,daily_max_drawdown=dd,cash_received_per_initial_unit=cash,unreinvested_total_return=(data[end][0]+cash)/data[start][0]-1,nav_end=data[end][0],dates=[d.isoformat() for d in days])
def main():
    import akshare as ak
    root=Path(__file__).parent
    d=json.loads((root/'data/cash_candidates_v60.json').read_text())
    accepted={};issues={};calendar=None
    for c,f in d['funds'].items():
        try:
            rows=records(ak.fund_open_fund_info_em(symbol=c,indicator='单位净值走势'),['净值日期','单位净值','日增长率'])
            r=evaluate(rows,{iso(day):amount for day,amount in f['events']})
            dates=r.pop('dates')
            if calendar is None:calendar=dates
            if dates!=calendar:raise ValueError('Different observed NAV calendar')
            accepted[c]=r
        except Exception as e:issues[c]=str(e)
    print(json.dumps(dict(status='provisional_daily_reconciliation',start=str(START),end=str(END),accepted=accepted,issues=issues),ensure_ascii=False))
    if not accepted:raise SystemExit(1)
if __name__=='__main__':main()
