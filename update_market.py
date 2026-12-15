"""Public-only snapshot. No personal ledger, no trades. Fail closed on source errors."""
import argparse, datetime as dt, json, math, os, re, time
from pathlib import Path
from zoneinfo import ZoneInfo

def n(value, positive=False):
    try:
        v=float(value)
        return v if math.isfinite(v) and (not positive or v>0) else None
    except (ValueError,TypeError): return None

def require(df, fields, min_rows=1):
    missing=set(fields)-set(df.columns)
    if missing or len(df)<min_rows: raise ValueError(f'Incomplete response: {len(df)} rows, missing {missing}')
    return df.to_dict('records')

def call(fn, **kw):
    for i in range(3):
        try: return fn(**kw)
        except Exception as exc:
            # Respect explicit provider throttling; do not extend an IP block.
            if exc.__class__.__name__ in ('Push2RateLimitError','RateLimitError') or getattr(getattr(exc,'response',None),'status_code',None)==429:
                raise
            if i==2: raise
            time.sleep(2**i)

def code(v):
    s=str(v).strip(); return s if re.fullmatch(r'\d{6}',s) else None

def date(v):
    try: return dt.date.fromisoformat(str(v)[:10])
    except (ValueError,TypeError): return None

def collect_dividends(ak, day, report_years, pause=.25):
    events={}; covered=[]
    fields=['代码','方案进度','现金分红-现金分红比例','除权除息日']
    for y in report_years:
        for md in ('0331','0630','0930','1231'):
            period=f'{y}{md}'
            # Empty interim results cannot be distinguished from an upstream failure.
            rows=require(call(ak.stock_fhps_em,date=period),fields,100 if md=='1231' else 0)
            covered.append(period)
            for r in rows:
                if r['方案进度']!='实施分配': continue
                cash=n(r['现金分红-现金分红比例'],True)
                if cash is None: continue
                c=code(r['代码']); ex=date(r['除权除息日'])
                if not c or not ex: raise ValueError(f'Invalid implemented dividend in {period}')
                if ex>day: continue
                k=(c,ex.isoformat())
                if k in events:
                    if events[k]['raw_cash_ratio']!=cash or events[k]['period']!=period:
                        raise ValueError(f'Ambiguous dividend event {k}; verify source before publication')
                    continue
                events[k]={'period':period,'ex_date':ex.isoformat(),'raw_cash_ratio':cash}
            if pause: time.sleep(pause)
    grouped={}
    for (c,_), e in events.items(): grouped.setdefault(c,[]).append(e)
    for v in grouped.values(): v.sort(key=lambda e:(e['period'],e['ex_date']))
    return grouped,covered

def financial(ak, day, yr, pause=.25):
    result={}
    for y in range(yr-2,yr+1):
        fields=['股票代码','净利润-净利润','净资产收益率','每股经营现金流量','所处行业','最新公告日期']
        rows=require(call(ak.stock_yjbb_em,date=f'{y}1231'),fields,2000)
        seen=set()
        for r in rows:
            c=code(r['股票代码']); announced=date(r['最新公告日期'])
            if not c or not announced or announced>day: continue
            if c in seen: raise ValueError(f'Duplicate financial row {c} {y}')
            seen.add(c); industry=str(r['所处行业']).strip()
            result.setdefault(c,{})[y]={'year':y,'profit':n(r['净利润-净利润']),'roe':n(r['净资产收益率']),'ocfps':n(r['每股经营现金流量']),'industry':industry if industry and industry.lower() not in ('nan','none','--') else None,'announced':announced.isoformat()}
        if pause: time.sleep(pause)
    balance={}
    rows=require(call(ak.stock_zcfz_em,date=f'{yr}1231'),['股票代码','资产-总资产','负债-总负债','公告日期'],2000)
    for r in rows:
        c=code(r['股票代码']); announced=date(r['公告日期']); a=n(r['资产-总资产'],True); l=n(r['负债-总负债'])
        if not c or not announced or announced>day: continue
        if c in balance: raise ValueError(f'Duplicate balance row {c}')
        balance[c]=l/a*100 if a and l is not None and l>=0 else None
    return result,balance

def snapshot(ak, day, years=10, pause=.25):
    # Before July, the prior year's distributions may still be underway.
    yr=day.year-1 if day.month>=7 else day.year-2
    report_years=list(range(yr-years+1,yr+1))
    stock=require(call(ak.stock_zh_a_spot_em),['代码','名称','最新价','市盈率-动态','市净率'],3000)
    etf=require(call(ak.fund_etf_spot_em),['代码','名称','最新价'],200)
    events,covered=collect_dividends(ak,day,report_years,pause)
    fin,balances=financial(ak,day,yr,pause)
    result=[]; seen=set()
    for kind,rows in [('stock',stock),('etf',etf)]:
        for r in rows:
            c=code(r['代码']); name=str(r['名称']).strip()
            if not c or not name or name.lower()=='nan' or (kind,c) in seen: raise ValueError('Invalid/duplicate symbol '+str(c))
            seen.add((kind,c)); ev=events.get(c,[]) if kind=='stock' else []
            result.append(dict(kind=kind,code=c,name=name,price=n(r['最新价'],True),pe=n(r.get('市盈率-动态')) if kind=='stock' else None,pb=n(r.get('市净率')) if kind=='stock' else None,annual_years=sorted({int(e['period'][:4]) for e in ev if e['period'].endswith('1231')}),dividend_years=sorted({int(e['period'][:4]) for e in ev}),dividend_events=ev,financial=[v for _,v in sorted(fin.get(c,{}).items())] if kind=='stock' else [],debt_ratio=balances.get(c) if kind=='stock' else None))
    if sum(r['price'] is not None for r in result)<len(result)*.8: raise ValueError('Too many missing quotes')
    if sum(bool(r['financial']) for r in result if r['kind']=='stock')<len(stock)*.7: raise ValueError('Financial coverage below 70%')
    return dict(schema=2,mode='live',fetched_date=day.isoformat(),source='AKShare / 东方财富：行情、报告期分红、业绩报告、资产负债表',report_years=report_years,covered_periods=covered,financial_year=yr,rows=result)

def publish(path,data):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        old=json.loads(path.read_text(encoding='utf-8'))
        if old.get('mode')=='live' and (data.get('mode')!='live' or data['fetched_date']<old['fetched_date'] or len(data['rows'])<.85*len(old['rows'])): raise ValueError('Reject stale, fixture or sharply reduced snapshot')
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf-8'); os.replace(tmp,path)

def main():
    p=argparse.ArgumentParser();p.add_argument('--out',default='data/market.json');p.add_argument('--years',type=int,default=10,choices=range(5,21));args=p.parse_args()
    import akshare as ak
    day=dt.datetime.now(ZoneInfo('Asia/Shanghai')).date(); data=snapshot(ak,day,args.years);publish(args.out,data);print(f'Updated {len(data["rows"])} public symbols: {args.out}')
if __name__=='__main__':main()
