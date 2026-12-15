"""Monthly investment strategy comparison; synthetic capital, no orders.
All returns, weights and proportional trading costs are decimal fractions.
NAV return includes reinvestment; actual cash income is NOT measured here.
"""
import math
from analytics_v5 import number,month_id,date

def allocate(holdings,cash,weights,fee,policy,month,threshold):
    existing=sum(holdings.values())
    total=existing+cash
    if total<=0:raise ValueError('No investable assets')
    rebalance=(policy=='annual' and month.endswith('-01')) or policy=='monthly' or (policy=='threshold' and existing>0 and max(abs(holdings[k]/existing-w) for k,w in weights.items())>threshold)
    if rebalance:
        # Solve V + fee * gross traded notional(V) = existing + external cash.
        # With fee < 1 and weights summing to 1 this is strictly monotonic.
        lo,hi=0.,total
        for _ in range(70):
            mid=(lo+hi)/2
            gross=sum(abs(mid*w-holdings[k]) for k,w in weights.items())
            if mid+fee*gross>total:hi=mid
            else:lo=mid
        new={k:lo*w for k,w in weights.items()}
    else:
        spend=cash/(1+fee)
        if policy in ('gap','annual','threshold'):
            gaps={k:max(0,(existing+spend)*w-holdings[k]) for k,w in weights.items()}
            gap=sum(gaps.values())
            new={k:holdings[k]+(spend*gaps[k]/gap if gap else 0) for k in weights}
        else:
            new={k:holdings[k]+spend*w for k,w in weights.items()}
    buy=sum(max(0,new[k]-holdings[k]) for k in weights)
    sell=sum(max(0,holdings[k]-new[k]) for k in weights)
    cost=fee*(buy+sell)
    if not math.isclose(sum(new.values())+cost,total,rel_tol=1e-10,abs_tol=1e-8):
        raise ValueError('Self-financing condition failed')
    return new,buy,sell,cost,rebalance

def simulate(rows,weights,initial=0,monthly=5000,fee=.001,policy='annual',threshold=.05):
    if policy not in ('fixed','gap','annual','monthly','threshold'):raise ValueError('Unknown policy')
    initial=number(initial,'initial');monthly=number(monthly,'monthly');fee=number(fee,'fee');threshold=number(threshold,'threshold')
    if initial<0 or monthly<0 or initial+monthly<=0 or not 0<=fee<=.05 or not 0<=threshold<=1:raise ValueError('Invalid simulation parameters')
    weights={k:number(w,'weight') for k,w in weights.items()}
    if not weights or min(weights.values())<0 or abs(sum(weights.values())-1)>1e-9:raise ValueError('Invalid allocation')
    months=[month_id(r['month']) for r in rows]
    if not months or any(b-a!=1 for a,b in zip(months,months[1:])):raise ValueError('Missing or duplicate month')
    holdings={k:0. for k in weights};twr=peak=1.;dd=0.;fees=buys=sells=0.;count=0;path=[]
    for i,row in enumerate(rows):
        # Decisions precede current-month returns.
        if set(row['returns'])!=set(weights):raise ValueError('Asset return mismatch')
        returns={k:number(v,'return') for k,v in row['returns'].items()}
        if min(returns.values())<=-1:raise ValueError('Invalid return')
        cash=monthly+(initial if i==0 else 0)
        before=sum(holdings.values())+cash
        holdings,b,s,c,reb=allocate(holdings,cash,weights,fee,policy,row['month'],threshold)
        fees+=c;buys+=b;sells+=s;count+=int(reb and s>1e-8)
        holdings={k:v*(1+returns[k]) for k,v in holdings.items()}
        after=sum(holdings.values())
        if not math.isfinite(after) or after<=0:raise ValueError('Invalid ending value')
        twr*=after/before;peak=max(peak,twr);dd=min(dd,twr/peak-1)
        path.append({'month':row['month'],'balance':after,'wealth_index':twr,'contributed':initial+monthly*(i+1)})
    invested=initial+monthly*len(rows)
    return {'policy':policy,'fee_rate':fee,'invested':invested,'final_value':after,'profit':after-invested,'fees':fees,'buy_notional':buys,'sell_notional':sells,'sell_rebalances':count,'annualized_time_weighted_return':twr**(12/len(rows))-1 if len(rows)>=12 else None,'month_end_max_drawdown':dd,'ending_weights':{k:v/after for k,v in holdings.items()},'path':path}

def research(funds,asof):
    ids=('512890','510300','511010')
    if any(c not in funds or funds[c].get('status')!='provider_reconciled_proxy' for c in ids):raise ValueError('Missing reconciled series')
    maps={}
    for c in ids:
        series=funds[c]['monthly'];maps[c]={r['month']:r for r in series}
        if len(series)!=len(maps[c]):raise ValueError('Duplicate monthly observation')
    keys=sorted(set.intersection(*(set(m) for m in maps.values())))
    if len(keys)!=95 or keys[0]!='2019-01' or keys[-1]!='2026-11':raise ValueError('Fixed research window missing')
    if date(asof)<=date('2026-11-30'):raise ValueError('Incomplete window')
    for m in keys:
        ends={maps[c][m]['end_date'] for c in ids}
        if len(ends)!=1 or date(next(iter(ends))).strftime('%Y-%m')!=m:raise ValueError('Unequal month-end dates')
    rows=[{'month':m,'returns':{c:maps[c][m]['return'] for c in ids}} for m in keys]
    summaries=[]
    for name,w in [('red',{'512890':1,'510300':0,'511010':0}),('70_30',{'512890':.7,'510300':0,'511010':.3}),('50_20_30',{'512890':.5,'510300':.2,'511010':.3}),('50_50',{'512890':.5,'510300':0,'511010':.5})]:
        for policy in ('fixed','gap','annual','monthly','threshold'):
            result=simulate(rows,w,fee=.001,policy=policy)
            summaries.append({'allocation':name,**{k:v for k,v in result.items() if k!='path'}})
    sensitivity=[]
    w={'512890':.7,'510300':0,'511010':.3}
    for fee in (0,.001,.003):
        r=simulate(rows,w,fee=fee,policy='annual')
        sensitivity.append({k:v for k,v in r.items() if k!='path'})
    return {'status':'provisional_strategy_research','start':keys[0],'end':keys[-1],'months':len(keys),'monthly_contribution':5000,'initial':0,'cash_flow':'month_start','fee_assumption':'0.1% each side, proportional only; no minimum commission, taxes, spread or execution slippage separately modeled','threshold':.05,'source':'Provider NAV + reviewed historical cash and share actions; independent NAV audit outstanding','strategies':summaries,'cost_sensitivity_70_30_annual':sensitivity}

if __name__=='__main__':
    import argparse,json
    from pathlib import Path
    p=argparse.ArgumentParser();p.add_argument('input',type=Path);p.add_argument('--out',type=Path);a=p.parse_args()
    d=json.loads(a.input.read_text(encoding='utf-8'))
    r=research(d['funds'],d['fetched_date'])
    s=json.dumps(r,ensure_ascii=False,allow_nan=False,indent=2)
    if a.out:a.out.write_text(s,encoding='utf-8')
    print(s)
