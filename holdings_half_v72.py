"""Quarterly disclosed holdings only; no raw holdings persisted."""
import json,re,math
from analytics_v5 import overlap
CODES=('515450','563020','510880','515080','515100','159399')
DATE='2026-06-30'
def parse(rows):
    h=[];seen=set()
    for r in rows:
        if str(r['季度']).strip() not in ('2026年2季度','2026年2季度股票投资明细'):continue
        code=str(r['股票代码']).strip().zfill(6)
        if not re.fullmatch(r'\d{6}',code) or code in seen:raise ValueError('Invalid or duplicate stock')
        w=float(str(r['占净值比例']).strip().rstrip('%'))/100
        if not math.isfinite(w) or not 0<=w<=1:raise ValueError('Invalid weight: '+repr(r['占净值比例']))
        # Rounded zero is a disclosed weight, not proof of zero economic exposure.
        seen.add(code);h.append(dict(code=code,weight=w,industry='unknown'))
    if len(h)<10 or sum(r['weight'] for r in h)>1:raise ValueError('Incomplete or invalid disclosure: '+str(len(h))+' rows; labels='+repr(sorted({str(r['季度']) for r in rows})))
    return h
def main():
    import akshare as ak
    funds=[];issues={}
    for c in CODES:
        try:
            h=parse(ak.fund_portfolio_hold_em(symbol=c,date='2026').to_dict('records'))
            funds.append(dict(id=c,date=DATE,source='Eastmoney via AKShare',allocation=1/6,holdings=h))
        except Exception as e:issues[c]=str(e)
    result=overlap(dict(mode='fixture',source='Single-provider observed quarterly holdings; provisional, not independently audited',asof=DATE,funds=funds)) if len(funds)>=2 else None
    print(json.dumps(dict(status='provisional_halfyear_disclosed_holdings',date=DATE,coverage=[dict(code=f['id'],count=len(f['holdings']),rounded_zero_count=sum(r['weight']==0 for r in f['holdings']),weight=sum(r['weight'] for r in f['holdings'])) for f in funds],pairs=result['pairs'] if result else [],issues=issues),ensure_ascii=False,allow_nan=False))
    if len(funds)!=6:raise SystemExit(1)
if __name__=='__main__':main()
