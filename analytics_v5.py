"""Research-only analytics. All rates and weights are decimal fractions.
No network, orders or private account data. Input histories must be independently verified.
"""
import argparse
import datetime as dt
import json
import math
from pathlib import Path

def number(x, label):
    if isinstance(x, bool) or not isinstance(x,(float,int)) or not math.isfinite(x):
        raise ValueError(f'invalid {label}')
    return float(x)

def date(s):
    if not isinstance(s,str): raise ValueError('date required')
    d=dt.date.fromisoformat(s)
    if d.isoformat()!=s: raise ValueError('ISO date required')
    return d

def month_id(s):
    if not isinstance(s,str) or len(s)!=7: raise ValueError('YYYY-MM required')
    d=date(s+'-01')
    return d.year*12+d.month-1

def metadata(d):
    if d.get('mode') not in ('verified','fixture'): raise ValueError('explicit verified or fixture mode required')
    if not isinstance(d.get('source'),str) or not d['source'].strip(): raise ValueError('source required')
    return date(d['asof'])

def valuation(d):
    """Empirical midpoint rank against prior observations only, not a buy signal."""
    asof=metadata(d)
    metric=d.get('metric')
    if metric not in ('pe','pb','dividend_yield'): raise ValueError('unknown valuation metric')
    basis=d.get('basis')
    if not isinstance(basis,str) or not basis.strip(): raise ValueError('consistent metric basis required')
    current=number(d['current'],'current')
    if current<=0: raise ValueError('positive current required')
    seen=set(); past=[]; excluded=0
    for row in d['history']:
        day=date(row['date'])
        if day>=asof or day in seen: raise ValueError('future/current/duplicate observation')
        seen.add(day)
        value=row.get('value')
        if value is None: excluded+=1;continue
        value=number(value,'historical value')
        if value<=0: excluded+=1;continue
        past.append((day,value))
    past.sort()
    # A research threshold, not a guarantee of representative history.
    if len(past)<24 or (past[-1][0]-past[0][0]).days<365*2:
        return {'mode':d['mode'],'status':'insufficient_history','valid':len(past),'excluded':excluded,'percentile':None}
    values=[v for _,v in past]
    rank=(sum(v<current for v in values)+.5*sum(v==current for v in values))/len(values)
    return {'mode':d['mode'],'status':'computed','metric':metric,'basis':basis,'asof':d['asof'],'source':d['source'],'valid':len(past),'excluded':excluded,'first':past[0][0].isoformat(),'last':past[-1][0].isoformat(),'percentile':rank,'direction':'higher_yield' if metric=='dividend_yield' else 'higher_multiple'}

def fund(d, asof):
    if date(d['date'])!=asof: raise ValueError('mixed holding dates')
    if not isinstance(d.get('source'),str) or not d['source'].strip(): raise ValueError('fund source required')
    h={}; sectors={}
    for r in d['holdings']:
        code=r['code']; sector=r.get('industry') or 'unknown'
        if not isinstance(code,str) or not code.strip() or code in h: raise ValueError('missing/duplicate holding')
        w=number(r['weight'],'holding weight')
        if not 0<=w<=1: raise ValueError('holding weight outside [0,1]')
        h[code]=w; sectors[code]=sector
    if sum(h.values())>1+1e-9: raise ValueError('holdings above 100% NAV')
    return h,sectors

def overlap(d):
    """Disclosed direct-equity overlap, not a correlation estimate.
    Unknown residual is not automatically treated as cash or zero overlap.
    """
    asof=metadata(d); funds=d['funds']
    if len(funds)<2: raise ValueError('at least two funds')
    ids=set(); total=0; allstocks={}; allsectors={}; records=[]; industry={}
    for f in funds:
        ident=f['id']
        if not isinstance(ident,str) or not ident or ident in ids: raise ValueError('duplicate fund')
        ids.add(ident)
        allocation=number(f['allocation'],'portfolio allocation')
        if not 0<=allocation<=1: raise ValueError('invalid allocation')
        total+=allocation
        h,sectors=fund(f,asof)
        records.append((ident,allocation,h))
        for code,w in h.items():
            s=sectors[code]
            if code in allsectors and allsectors[code]!=s: raise ValueError('industry classification conflict')
            allsectors[code]=s; allstocks[code]=allstocks.get(code,0)+allocation*w
            industry[s]=industry.get(s,0)+allocation*w
    if total>1+1e-9: raise ValueError('fund allocation above 100%')
    pairs=[]
    for i,(a,_,h) in enumerate(records):
        for b,_,j in records[i+1:]:
            lower=sum(min(h[c],j[c]) for c in h.keys() & j.keys())
            pairs.append({'a':a,'b':b,'disclosed_overlap':lower,'coverage_a':sum(h.values()),'coverage_b':sum(j.values())})
    return {'mode':d['mode'],'asof':d['asof'],'source':d['source'],'pairs':pairs,'known_equity_exposure':sum(allstocks.values()),'unclassified_portfolio_weight':max(0,1-sum(allstocks.values())),'industry_exposure':industry,'largest_positions':sorted(allstocks.items(),key=lambda x:-x[1])[:10]}

def backtest(d):
    """Month-start external contribution; annual January or monthly rebalance.
    Returns must be fund total-return NAV, already net of fund operating costs.
    No transaction costs, taxes, or intra-month drawdown. No timing/lookahead.
    """
    asof=metadata(d)
    if d.get('basis')!='total_return_nav': raise ValueError('total-return NAV required')
    initial=number(d['initial'],'initial'); contribution=number(d['monthly_contribution'],'contribution')
    if initial<0 or contribution<0 or initial+contribution<=0: raise ValueError('invalid cash flows')
    weights={k:number(v,'weight') for k,v in d['weights'].items()}
    if not weights or min(weights.values())<0 or abs(sum(weights.values())-1)>1e-9: raise ValueError('weights must sum to one')
    method=d['rebalance']
    if method not in ('monthly','annual','never'): raise ValueError('unsupported rebalance')
    rows=d['returns']; ids=[month_id(r['month']) for r in rows]
    if not ids or any(b-a!=1 for a,b in zip(ids,ids[1:])): raise ValueError('contiguous sorted months required')
    if ids[-1]>=asof.year*12+asof.month-1: raise ValueError('incomplete or future month')
    positions={k:initial*v for k,v in weights.items()}
    twr=1.; peak=1.; mdd=0.; path=[]
    for i,row in enumerate(rows):
        if set(row['returns'])!=set(weights): raise ValueError('asset series mismatch')
        returns={k:number(v,'return') for k,v in row['returns'].items()}
        if min(returns.values())<=-1: raise ValueError('return <= -100% unsupported')
        for k,w in weights.items(): positions[k]+=contribution*w
        before=sum(positions.values())
        if method=='monthly' or (method=='annual' and row['month'].endswith('-01')):
            positions={k:before*w for k,w in weights.items()}
        for k,r in returns.items(): positions[k]*=1+r
        end=sum(positions.values())
        if not math.isfinite(end) or end<=0: raise ValueError('invalid portfolio balance')
        twr*=end/before;peak=max(peak,twr);mdd=min(mdd,twr/peak-1)
        path.append({'month':row['month'],'balance':end,'wealth_index':twr,'contributed':initial+contribution*(i+1)})
    invested=initial+contribution*len(rows)
    return {'mode':d['mode'],'source':d['source'],'asof':d['asof'],'months':len(rows),'final_value':path[-1]['balance'],'invested':invested,'profit':path[-1]['balance']-invested,'total_time_weighted_return':twr-1,'annualized_time_weighted_return':twr**(12/len(rows))-1 if len(rows)>=12 else None,'month_end_max_drawdown':mdd,'path':path,'ending_weights':{k:v/path[-1]['balance'] for k,v in positions.items()}}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('operation',choices=['valuation','overlap','backtest'])
    p.add_argument('input',type=Path)
    a=p.parse_args()
    d=json.loads(a.input.read_text(encoding='utf-8'))
    print(json.dumps({'valuation':valuation,'overlap':overlap,'backtest':backtest}[a.operation](d),ensure_ascii=False,allow_nan=False,indent=2))
if __name__=='__main__': main()
