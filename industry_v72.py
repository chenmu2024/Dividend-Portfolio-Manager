"""Industry NAV exposures; never normalize unknown residual away."""
import json,math
from holdings_probe_v68 import CODES
DATE='2026-06-30'
def parse(rows):
    out={}
    for r in rows:
        if str(r['截止时间'])[:10]!=DATE:continue
        name=str(r['行业类别']).strip()
        w=float(r['占净值比例'])/100
        if not name or name.lower() in ('nan','none') or name in out or not math.isfinite(w) or not 0<=w<=1:raise ValueError('Invalid industry row')
        out[name]=w
    if not out or sum(out.values())>1.0005:raise ValueError('Invalid industry coverage')
    return out
def main():
    import akshare as ak
    funds={};issues={}
    for c in CODES:
        try:
            h=parse(ak.fund_portfolio_industry_allocation_em(symbol=c,date='2026').to_dict('records'))
            funds[c]=dict(coverage=sum(h.values()),largest=sorted(h.items(),key=lambda x:-x[1])[:3],financial=h.get('金融业'),mining=h.get('采矿业'))
        except Exception as e:issues[c]=str(e)
    print(json.dumps(dict(status='provisional_industry',date=DATE,funds=funds,issues=issues),ensure_ascii=False,allow_nan=False))
    if len(funds)!=6:raise SystemExit(1)
if __name__=='__main__':main()
