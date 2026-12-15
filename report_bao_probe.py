"""Read the successful probe artifact; no provider calls."""
import argparse, json
from pathlib import Path
from analytics_v5 import valuation
def report(d):
    if d.get('status')!='probe_only' or not d.get('source','').startswith('BaoStock '):raise ValueError('Expected BaoStock probe artifact')
    result=[]
    for stock in d['rows']:
        hist=stock['monthly']
        latest=hist[-1]
        row={'code':stock['code'],'date':latest['date'],'price':latest['price'],'observations':len(hist)}
        for metric,field in [('pe','pe_ttm'),('pb','pb_mrq')]:
            row[field]=latest[field]
            if latest[field] is None or latest[field]<=0:
                row[field+'_percentile']=None
                continue
            data=dict(mode='verified',source=d['source']+'; probe 49511816229, not independently reconciled',asof=latest['date'],metric=metric,basis=field,current=latest[field],history=[{'date':h['date'],'value':h[field]} for h in hist[:-1]])
            computed=valuation(data)
            row[field+'_percentile']=computed['percentile']
            row[field+'_valid_history']=computed['valid']
        result.append(row)
    return {'status':'research_probe_only','source':d['source'],'note':'Provider observations, not cross-verified; no buy signal; empirical month-end sample rank against earlier observations only','rows':result}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('input',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    r=report(json.loads(a.input.read_text(encoding='utf-8')))
    content=json.dumps(r,ensure_ascii=False,allow_nan=False,indent=2)
    a.output.write_text(content,encoding='utf-8')
    print(content)
