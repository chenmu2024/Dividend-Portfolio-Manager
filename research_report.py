"""Conservative research coverage report. No automatic selection from incomplete data."""
import argparse, datetime as dt, json, math
from pathlib import Path

def valid(x):
    return not isinstance(x,bool) and isinstance(x,(int,float)) and math.isfinite(x)

def date(s):
    if not isinstance(s,str): raise ValueError('missing date')
    d=dt.date.fromisoformat(s)
    if d.isoformat()!=s: raise ValueError('invalid date')
    return d

def keyed(rows):
    out={}
    for row in rows:
        c=row['code']
        if not isinstance(c,str) or not c or c in out:raise ValueError('invalid/duplicate code')
        out[c]=row
    return out

def report(valuations, financial=None):
    if valuations.get('status')!='research_probe_only' or not valuations.get('source','').startswith('BaoStock '):
        raise ValueError('expected valuation probe report')
    vs=keyed(valuations['rows'])
    fs={}
    if financial is not None:
        if financial.get('status')!='probe_only' or financial.get('source')!='BaoStock':raise ValueError('expected financial probe')
        asof=date(financial['fetched_date'])
        years=financial['report_years']
        if len(years)!=3 or years!=list(range(asof.year-3,asof.year)):raise ValueError('unexpected report years')
        fs=keyed(financial['rows'])
    out=[]
    for code,v in sorted(vs.items()):
        day=date(v['date'])
        if financial is not None and day>asof:raise ValueError('valuation date after financial collection')
        valuation_ok=all(valid(v.get(k)) and v[k]>0 for k in ('pe_ttm','pb_mrq')) and all(valid(v.get(k)) and 0<=v[k]<=1 for k in ('pe_ttm_percentile','pb_mrq_percentile'))
        row={'code':code,'valuation_date':day.isoformat(),'valuation_observed':valuation_ok,'financial_observed':False,'dividend_observed':False,'financial_years':[],'positive_profit_years':[],'observed_cash_events':0,'score':None,'status':'待核查','missing':['完整复权每股分红历史及支付率','完整现金流金额及资本开支','独立来源核对']}
        if not valuation_ok:row['missing'].append('有效历史估值')
        if code not in fs:
            row['missing']+=['近三年完整财务记录','现金分红事件']
        else:
            f=fs[code]
            seen=set()
            for record in f['financials']:
                year=record['year']
                if year not in years or year in seen:raise ValueError('duplicate or unexpected financial year')
                seen.add(year)
                profit=record.get('profit')
                balance=record.get('balance')
                cash=record.get('cashflow')
                for x in (profit,balance,cash):
                    if x is not None and (date(x['pub_date'])>asof or x['stat_date']!=f'{year}-12-31'):raise ValueError('invalid report date')
                if profit and valid(profit['values'].get('netProfit')) and profit['values']['netProfit']>0:
                    row['positive_profit_years'].append(year)
                if profit and balance and cash and all(valid(profit['values'].get(k)) for k in ('netProfit','roeAvg','epsTTM')) and valid(balance['values'].get('liabilityToAsset')) and valid(cash['values'].get('CFOToOR')):
                    row['financial_years'].append(year)
            row['financial_observed']=len(row['financial_years'])==len(years)
            if not row['financial_observed']:row['missing'].append('近三年财务字段不全')
            event_keys=set()
            for group in f['dividends']:
                if group.get('issue'):
                    if group['same_year_paid_events']:raise ValueError('Unresolved group contains accepted events')
                    row['missing'].append('分红事件冲突：'+str(group['operate_year']))
                for event in group['same_year_paid_events']:
                    pay=date(event['pay_date'])
                    key=(event['pay_date'],event.get('ex_date'))
                    if pay>asof or pay.year!=group['operate_year'] or key in event_keys or not valid(event['cash_per_share_before_tax']) or event['cash_per_share_before_tax']<=0:
                        raise ValueError('invalid cash event')
                    event_keys.add(key)
            row['observed_cash_events']=len(event_keys)
            row['dividend_observed']=bool(event_keys)
            if not event_keys:row['missing'].append('尚无已核实到账事件观测（不等于零分红）')
        if code=='sh.601398':row['missing'].append('银行监管指标专项核查')
        out.append(row)
    return {'status':'coverage_report_only','source':valuations['source'],'scope':'有限样本，非全市场筛选','sample_count':len(out),'valuation_observed_count':sum(r['valuation_observed'] for r in out),'financial_observed_count':sum(r['financial_observed'] for r in out),'dividend_observed_count':sum(r['dividend_observed'] for r in out),'eligible_for_scoring':0,'rows':out}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('valuation',type=Path);p.add_argument('--financial',type=Path);p.add_argument('--out',type=Path)
    a=p.parse_args()
    v=json.loads(a.valuation.read_text(encoding='utf-8'))
    f=json.loads(a.financial.read_text(encoding='utf-8')) if a.financial else None
    r=report(v,f);s=json.dumps(r,ensure_ascii=False,allow_nan=False,indent=2)
    if a.out:a.out.write_text(s,encoding='utf-8')
    print(s)
if __name__=='__main__':main()
