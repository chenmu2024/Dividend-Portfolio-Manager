"""Small, bounded BaoStock financial data acceptance test.
No full-market crawl, no personal data, no trade recommendations, no production publication.
"""
import argparse, datetime as dt, json, math, time
from pathlib import Path
from probe_sources import bs_rows, today

SYMBOLS=('sh.600900','sh.601398','sz.000333')
def valid_date(s):
    try: return dt.date.fromisoformat(s)
    except (ValueError,TypeError): return None
def num(s):
    try:
        x=float(s);return x if math.isfinite(x) else None
    except (ValueError,TypeError):return None

def dividend_rows(rows, code, year, asof):
    """Pay-calendar observations, not fiscal-year DPS; missing pay date is unconfirmed."""
    result=[];seen={}
    for r in rows:
        if r['code']!=code:raise ValueError('Dividend symbol mismatch')
        pay=valid_date(r['dividPayDate'])
        dps=num(r['dividCashPsBeforeTax'])
        if not pay or pay.year!=year or pay>asof or dps is None or dps<=0:continue
        ex=valid_date(r.get('dividOperateDate'))
        key=(pay.isoformat(),ex.isoformat() if ex else None)
        if key in seen:
            if seen[key]==r:continue  # Exact upstream duplicate only.
            raise ValueError('Ambiguous duplicate cash event')
        seen[key]=r
        result.append({'pay_date':key[0],'ex_date':key[1],'cash_per_share_before_tax':dps,'raw':r})
    return result

def annual_row(rows, code, year, asof, fields):
    accepted=[]
    for r in rows:
        if r['code']!=code:raise ValueError('Financial symbol mismatch')
        if r['statDate']!=f'{year}-12-31':raise ValueError('Unexpected financial report period')
        pub=valid_date(r['pubDate'])
        if pub and pub<=asof:
            accepted.append({'pub_date':pub.isoformat(),'stat_date':r['statDate'],'values':{k:num(r[k]) for k in fields},'raw':r})
    if not accepted:return None
    accepted.sort(key=lambda x:x['pub_date'])
    if len(accepted)>1 and accepted[-1]['pub_date']==accepted[-2]['pub_date'] and accepted[-1]!=accepted[-2]:raise ValueError('Conflicting financial records')
    return accepted[-1]

def collect(bs, asof, pause=.5):
    def call(fn,expected,**kwargs):
        rows=bs_rows(fn(**kwargs),expected)
        if pause:time.sleep(pause)
        return rows
    # Separate calendar payment years from completed financial years.
    years=list(range(asof.year-3,asof.year))
    basic=[]
    for code in SYMBOLS:
        rows=call(bs.query_stock_basic,['code','code_name','ipoDate','outDate','type','status'],code=code)
        if len(rows)!=1 or rows[0]['code']!=code:raise ValueError('Unexpected security master sample')
        basic.extend(rows)
    stocks={r['code']:r for r in basic}
    print('SECURITY MASTER SAMPLE:',len(basic),'records',flush=True)
    result=[]
    for code in SYMBOLS:
        if code not in stocks:raise ValueError('Missing research symbol')
        item={'code':code,'basic':stocks[code],'dividends':[],'financials':[]}
        for year in years:
            dr=call(bs.query_dividend_data,['code','dividPayDate','dividCashPsBeforeTax','dividOperateDate'],code=code,year=str(year),yearType='operate')
            # operate year is ex-date year, not necessarily pay year; preserve all raw rows.
            try:
                events=dividend_rows(dr,code,year,asof)
                issue=None
            except ValueError as exc:
                # Preserve all raw rows; do not count ambiguous payments.
                events=[]; issue=str(exc)
                print('DIVIDEND REVIEW:',code,year,issue,flush=True)
            item['dividends'].append({'operate_year':year,'raw':dr,'same_year_paid_events':events,'issue':issue})
            f={'year':year}
            for key,fn,fields in [
                ('profit',bs.query_profit_data,['netProfit','roeAvg','epsTTM']),
                ('balance',bs.query_balance_data,['liabilityToAsset']),
                ('cashflow',bs.query_cash_flow_data,['CFOToOR'])]:
                rows=call(fn,['code','pubDate','statDate']+fields,code=code,year=year,quarter=4)
                f[key]=annual_row(rows,code,year,asof,fields)
            item['financials'].append(f)
        result.append(item)
        print('SYMBOL:',code,'dividend raw rows',sum(len(v['raw']) for v in item['dividends']),
              'paid events',sum(len(v['same_year_paid_events']) for v in item['dividends']),
              'profit years',sum(v['profit'] is not None for v in item['financials']),
              'balance years',sum(v['balance'] is not None for v in item['financials']),
              'cashflow years',sum(v['cashflow'] is not None for v in item['financials']),flush=True)
    return {'status':'probe_only','source':'BaoStock','fetched_date':asof.isoformat(),'security_master_count':len(basic),'security_master':basic,'report_years':years,'rows':result,'limitations':['operate year query is not complete payment-year or fiscal-year coverage','raw DPS not adjusted for changes in share capital','CFOToOR is a ratio, not operating cash amount or free cash flow','no bank regulatory indicators','no independent reconciliation']}

def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    import baostock as bs
    login=bs.login()
    if login.error_code!='0':raise RuntimeError('BaoStock login failed: '+login.error_msg)
    try:d=collect(bs,today())
    finally:bs.logout()
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(d,ensure_ascii=False,allow_nan=False),encoding='utf-8')
    print('FINANCIAL PROBE COMPLETE:',len(d['rows']),'symbols',flush=True)
if __name__=='__main__':main()
