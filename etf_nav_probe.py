"""Bounded ETF NAV/return acceptance; no raw data publication.
Provider daily growth is only a provisional total-return proxy, not independent verification.
"""
import argparse, datetime as dt, json, math, re, time
from pathlib import Path
from probe_sources import today
from analytics_v5 import backtest
CODES=('512890','510300','511010','563020')
def num(x):
    try:
        v=float(x)
        return v if math.isfinite(v) else None
    except (ValueError,TypeError):return None
def iso(x):
    return dt.date.fromisoformat(str(x)[:10])
def records(frame,required):
    if not set(required).issubset(frame.columns):raise ValueError('Missing columns: '+str(list(frame.columns)))
    return frame.to_dict('records')
def cash_amount(row):
    """Numeric values in 每10份分红 are yuan per ten units, not per unit."""
    vals=[]
    for field,divisor,pattern in [
        ('每份分红',1,r'\s*每份派现金\s*([0-9]+(?:\.[0-9]+)?)\s*元\s*'),
        ('每10份分红',10,r'\s*(?:每10份派现金\s*)?([0-9]+(?:\.[0-9]+)?)\s*(?:元)?\s*')]:
        if field not in row:continue
        value=row[field]
        if isinstance(value,bool):raise ValueError('Invalid dividend amount')
        if divisor==10:
            m=re.fullmatch(pattern,str(value))
            amount=float(m.group(1))/10 if m else None
        else:
            m=re.fullmatch(pattern,str(value))
            amount=float(m.group(1)) if m else None
        if amount is None or not math.isfinite(amount) or amount<=0:
            raise ValueError('Unrecognized dividend unit or amount: '+field)
        vals.append(amount)
    if not vals or any(not math.isclose(v,vals[0],rel_tol=1e-9,abs_tol=1e-12) for v in vals):
        raise ValueError('Missing or conflicting dividend units')
    return vals[0]
def cash_events(rows,asof):
    out={}
    for r in rows:
        day=iso(r['除息日'])
        if day>asof:continue
        amount=cash_amount(r)
        if day in out:raise ValueError('Ambiguous cash event')
        out[day]=amount
    return out
def compute(rows, events, asof, split_present=False, reviewed_splits=None):
    if split_present:raise ValueError('Share conversion requires separate adjustment')
    reviewed_splits=reviewed_splits or {}
    for day, action in reviewed_splits.items():
        if not isinstance(day,dt.date) or not math.isfinite(action['ratio']) or action['ratio']<=0 or not action.get('source'):
            raise ValueError('Invalid reviewed split')
    data={}
    for r in rows:
        day=iso(r['净值日期']);nav=num(r['单位净值']);growth=num(r['日增长率'])
        if day>asof or day in data or nav is None or nav<=0:raise ValueError('Invalid NAV date/value')
        data[day]=(nav,growth)
    dates=sorted(data)
    if len(dates)<250:raise ValueError('Insufficient NAV observations')
    if any(d not in data for d in events if dates[0]<d<=dates[-1]):raise ValueError('Dividend ex-date missing in NAV')
    if any(d not in data for d in reviewed_splits if dates[0]<d<=dates[-1]):raise ValueError('Reviewed split date missing in NAV')
    # Reconcile published daily percent growth against cash-adjusted unit NAV.
    # Tolerance 0.12 percentage points for rounded NAV and growth.
    wealth=1.; month_end={}; discrepancies=[]; max_gap=0; applied=[]
    for i,d in enumerate(dates):
        nav,growth=data[d]
        if i:
            prior=dates[i-1];max_gap=max(max_gap,(d-prior).days)
            action=reviewed_splits.get(d)
            if action:
                # Avoid ambiguous dividend entitlement on the same day as a split.
                if d in events:raise ValueError('Cash plus split on same date needs separate review')
                if action.get('post_nav') is None or abs(nav-action['post_nav'])>0.000051:
                    raise ValueError('Official split NAV not matched')
                expected=nav*action['ratio']/data[prior][0]-1
                # Split date return uses official ratio and matched post-split NAV.
                # Provider growth can be inconsistent on this date.
                if expected<=-1 or abs(expected)>.2:raise ValueError('Implausible adjusted split return')
                wealth*=1+expected
                applied.append({'date':d.isoformat(),'ratio':action['ratio'],'source':action['source']})
            else:
                expected=(nav+events.get(d,0))/data[prior][0]-1
                if growth is None or growth<=-100 or abs(growth/100-expected)>.0012:
                    discrepancies.append(d.isoformat())
                else:wealth*=1+expected
        month_end[d.strftime('%Y-%m')]=(d,wealth)
    if discrepancies:raise ValueError(f'NAV/cash return mismatch on {len(discrepancies)} dates, first {discrepancies[:3]}')
    if max_gap>16:raise ValueError('NAV gap exceeds 16 days')
    complete=[(k,d,w) for k,(d,w) in sorted(month_end.items()) if k<asof.strftime('%Y-%m')]
    if not complete:raise ValueError('No complete month')
    # Exclude first partial month by deriving returns only between observed month-end values.
    monthly=[]
    for (k0,d0,w0),(k,d,w) in zip(complete,complete[1:]):
        if d.year*12+d.month-(d0.year*12+d0.month)!=1:raise ValueError('Missing month')
        monthly.append({'month':k,'end_date':d.isoformat(),'return':w/w0-1})
    return {'nav_count':len(dates),'first':dates[0].isoformat(),'last':dates[-1].isoformat(),'monthly':monthly,'cash_events':len(events),'max_gap_days':max_gap,'reviewed_splits_applied':applied,'status':'provider_reconciled_proxy'}
def reviewed_cash(registry,code,start,end):
    if registry.get('schema')!=1 or registry.get('unit')!='CNY_per_fund_unit' or registry.get('status')!='crosschecked_public_lists_not_official_full_audit':
        raise ValueError('Unknown cash evidence schema/unit')
    if start<iso(registry['coverage_start']) or end>iso(registry['coverage_end']) or end<start:
        raise ValueError('Cash evidence does not cover research window')
    f=registry['funds'].get(code)
    if not f or len(set(f['sources']))<2 or any(not u.startswith('https://') for u in f['sources']):
        raise ValueError('Missing cash evidence sources')
    events={}
    for e in f['events']:
        day=iso(e['ex_date']);amount=e['cash_per_unit']
        if isinstance(amount,bool) or not isinstance(amount,(int,float)) or not math.isfinite(amount) or amount<=0 or day in events or not iso(registry['coverage_start'])<=day<=iso(registry['coverage_end']):
            raise ValueError('Invalid/duplicate cash evidence')
        events[day]=amount
    return {day:v for day,v in events.items() if start<=day<=end}

def collect(ak,code,asof):
    # Explicit separate endpoints; no push2 quote requests.
    nav=ak.fund_open_fund_info_em(symbol=code,indicator='单位净值走势')
    print('NAV',code,len(nav),list(nav.columns),flush=True)
    nav_rows=records(nav,['净值日期','单位净值','日增长率'])
    registry=json.loads((Path(__file__).parent/'data'/'reviewed_etf_actions.json').read_text(encoding='utf-8'))
    manual=registry['funds'].get(code)
    if manual:
        # Bounded research interval: initial listings/foldings before Dec 2018 excluded.
        # Reviewed event evidence covers the last available complete month only.
        cutoff=dt.date(2018,12,1)
        last_complete=asof.replace(day=1)-dt.timedelta(days=1)
        if last_complete>iso(registry['coverage_end']):raise ValueError('Reviewed corporate action evidence is stale')
        nav_rows=[r for r in nav_rows if cutoff<=iso(r['净值日期'])<=last_complete]
        cash_registry=json.loads((Path(__file__).parent/'data'/'reviewed_etf_cash.json').read_text(encoding='utf-8'))
        events=reviewed_cash(cash_registry,code,cutoff,last_complete)
        print('CACHED CASH EVIDENCE',code,len(events),flush=True)
        actions={iso(x['date']):x for x in manual['events'] if cutoff<=iso(x['date'])<=last_complete}
        result=compute(nav_rows,events,asof,reviewed_splits=actions)
        result['action_evidence']=manual
        result['cash_evidence']=cash_registry['funds'][code]['sources']
        result['cash_coverage_end']=cash_registry['coverage_end']
    else:
        dividends=ak.fund_open_fund_info_em(symbol=code,indicator='分红送配详情')
        print('DIVIDENDS',code,len(dividends),list(dividends.columns),flush=True)
        events=cash_events(records(dividends,['除息日']) if len(dividends) else [],asof)
        splits=ak.fund_open_fund_info_em(symbol=code,indicator='拆分详情')
        print('SPLITS',code,len(splits),list(splits.columns),flush=True)
        result=compute(nav_rows,events,asof,len(splits)>0)
    result['code']=code;return result
def combined(funds,asof):
    ids=('512890','510300','511010')
    if any(c not in funds for c in ids):return {'status':'insufficient_reconciled_series'}
    maps={c:{r['month']:r for r in funds[c]['monthly']} for c in ids}
    keys=sorted(set.intersection(*(set(m) for m in maps.values())))
    # Same valuation dates, and last complete month must be present.
    if len(keys)!=95 or keys[0]!='2019-01' or keys[-1]!=(asof.replace(day=1)-dt.timedelta(days=1)).strftime('%Y-%m'):
        return {'status':'insufficient_aligned_months'}
    if any(len({maps[c][m]['end_date'] for c in ids})!=1 for m in keys) or any(maps[c][keys[-1]]['end_date']!='2026-11-30' for c in ids):
        return {'status':'different_month_end_dates'}
    rows=[{'month':m,'returns':{c:maps[c][m]['return'] for c in ids}} for m in keys]
    out=[]
    for name,weights in [('red',{'512890':1,'510300':0,'511010':0}),('70_30',{'512890':.7,'510300':0,'511010':.3}),('50_20_30',{'512890':.5,'510300':.2,'511010':.3}),('broad',{'512890':0,'510300':1,'511010':0}),('bond',{'512890':0,'510300':0,'511010':1}),('50_50',{'512890':.5,'510300':0,'511010':.5})]:
        r=backtest(dict(mode='verified',source='Provider unit NAV/cash with daily growth check and reviewed split evidence; not independent full-history verification',asof=asof.isoformat(),basis='total_return_nav',initial=1000000,monthly_contribution=0,weights=weights,rebalance='annual',returns=rows))
        out.append({'name':name,**{k:r[k] for k in ('final_value','annualized_time_weighted_return','month_end_max_drawdown')}})
    return {'status':'provisional_provider_backtest','cash_evidence':'crosschecked public listings, not independent official full audit','start':keys[0],'end':keys[-1],'months':len(keys),'results':out}
def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--codes',nargs='+',choices=CODES,default=list(CODES));a=p.parse_args()
    import akshare as ak
    asof=today();funds={};issues={}
    for code in dict.fromkeys(a.codes):
        try:funds[code]=collect(ak,code,asof);print('RECONCILED',code,funds[code]['nav_count'],'monthly',len(funds[code]['monthly']),flush=True)
        except Exception as exc:
            issues[code]=f'{type(exc).__name__}: {exc}'
            print('ETF REVIEW',code,issues[code],flush=True)
            if exc.__class__.__name__ in ('RateLimitError','Push2RateLimitError') or getattr(getattr(exc,'response',None),'status_code',None)==429:break
        time.sleep(1)
    result={'status':'probe_only','source':'AKShare Eastmoney unit NAV, reviewed cash and share action evidence','fetched_date':asof.isoformat(),'funds':funds,'issues':issues,'backtest':combined(funds,asof)}
    a.out.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2),encoding='utf-8')
    # Log only coverage and derived aggregate metrics, never raw source history.
    print('ETF SUMMARY',json.dumps({'accepted':list(funds),'issues':issues,'backtest':result['backtest']},ensure_ascii=False,allow_nan=False),flush=True)
    if not funds:raise SystemExit('No reconciled ETF series; acceptance failed')
if __name__=='__main__':main()
