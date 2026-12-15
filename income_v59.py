"""Cash income, separate from NAV total returns. Research estimates, not personal advice."""
import argparse,datetime as dt,json,math
from pathlib import Path
from analytics_v5 import date,number
from etf_nav_probe import reviewed_cash,records,num,iso
ROOT=Path(__file__).resolve().parent
CODES=('512890','510300','511010')
def income(facts,actions,quotes):
    # A fixed, reviewed 12-month ex-dividend window, not a payment-date ledger.
    end=date(facts['coverage_end'])
    start=date('2025-12-01')
    if end!=date('2026-11-30'):raise ValueError('This research requires the reviewed 12-month window')
    out=[]
    for c in CODES:
        q=quotes[c]
        if date(q['date'])!=end:raise ValueError('NAV date mismatch')
        nav=number(q['nav'],'NAV')
        if nav<=0:raise ValueError('NAV must be positive')
        events=reviewed_cash(facts,c,start,end)
        # Translate historical cash to end-date units if a split occurred.
        a=actions['funds'][c]['events']
        normalized=[]
        for day,amount in sorted(events.items()):
            for x in a:
                split=date(x['date'])
                if day==split:raise ValueError('Same-day cash and split needs manual review')
                if day<split<=end:
                    ratio=number(x['ratio'],'split ratio')
                    if ratio<=0:raise ValueError('Invalid split')
                    amount/=ratio
            normalized.append({'ex_date':day.isoformat(),'cash_per_end_unit':amount})
        cash=sum(x['cash_per_end_unit'] for x in normalized)
        out.append({'code':c,'nav':nav,'nav_date':end.isoformat(),'cash_per_unit':cash,'events':len(normalized),'cash_yield_nav':cash/nav,'sources':facts['funds'][c]['sources']})
    return out
def scenarios(rows,capital=1000000,monthly_goal=10000):
    capital=number(capital,'capital');monthly_goal=number(monthly_goal,'goal')
    if capital<0 or monthly_goal<=0:raise ValueError('Invalid scenario')
    yields={r['code']:r['cash_yield_nav'] for r in rows}
    result=[]
    for name,w in [('red',[1,0,0]),('70_30',[.7,0,.3]),('50_20_30',[.5,.2,.3]),('50_50',[.5,0,.5]),('broad',[0,1,0]),('bond',[0,0,1])]:
        y=sum(wi*yields[c] for c,wi in zip(CODES,w))
        result.append({'allocation':name,'cash_yield':y,'annual_cash':capital*y,'monthly_equivalent':capital*y/12,'goal_capital':12*monthly_goal/y if y>0 else None,'cuts':[{'cut':cut,'annual_cash':capital*y*(1-cut),'goal_capital':12*monthly_goal/(y*(1-cut)) if y>0 else None} for cut in (.2,.4,.6)]})
    return result
def main():
    p=argparse.ArgumentParser();p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    import akshare as ak
    facts=json.loads((ROOT/'data/reviewed_etf_cash.json').read_text(encoding='utf-8'))
    actions=json.loads((ROOT/'data/reviewed_etf_actions.json').read_text(encoding='utf-8'))
    quotes={}
    for c in CODES:
        frame=ak.fund_open_fund_info_em(symbol=c,indicator='单位净值走势')
        values=[r for r in records(frame,['净值日期','单位净值']) if iso(r['净值日期'])==date(facts['coverage_end'])]
        if len(values)!=1:raise ValueError('Missing or duplicate reference NAV '+c)
        quotes[c]={'date':facts['coverage_end'],'nav':num(values[0]['单位净值'])}
    rows=income(facts,actions,quotes)
    result={'status':'provisional_cash_income','source':'Reviewed public cash event lists and Eastmoney unit NAV; not independently audited','start':'2025-12-01','end':facts['coverage_end'],'basis':'ex_date_gross_cash_per_current_unit_over_end_nav','capital':1000000,'monthly_goal':10000,'rows':rows,'scenarios':scenarios(rows),'limitations':['Gross historical distributions, not actual broker receipts','NAV denominator, not exchange execution price','Monthly equivalent does not imply monthly payments','No prediction, no sales, no reinvestment, no taxes','No cash distribution does not imply zero total return']}
    s=json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2)
    a.out.write_text(s,encoding='utf-8');print(s)
if __name__=='__main__':main()
