"""Fixed-window cash yield comparison, no imputation of missing NAV."""
import json,datetime as dt,math
from pathlib import Path
from cash_candidates_v60 import summarize
def compare(d,quotes):
    summarize(d)
    start,end='2025-12-01','2026-11-30'
    if d['asof']<end:raise ValueError('Incomplete observation window')
    rows=[]
    for code,f in d['funds'].items():
        q=quotes.get(code)
        cash=sum(a for day,a in f['events'] if start<=day<=end)
        if q is not None:
            if q['date']!=end or not math.isfinite(q['nav']) or q['nav']<=0:raise ValueError('Invalid reference NAV')
        rows.append({'code':code,'cash_per_unit':cash,'nav':q['nav'] if q else None,'cash_yield':cash/q['nav'] if q else None,'status':'provisional_single_source_nav' if q else 'missing_nav','cash_crosschecked':f['crosschecked']})
    return {'start':start,'end':end,'rows':rows}
if __name__=='__main__':
    root=Path(__file__).parent
    print(json.dumps(compare(json.loads((root/'data/cash_candidates_v60.json').read_text()),json.loads((root/'data/candidate_nav_v62.json').read_text())),ensure_ascii=False,indent=2))
