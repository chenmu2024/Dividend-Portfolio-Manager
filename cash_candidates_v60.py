"""Bounded candidate research; no price prediction or investment ranking."""
import json,datetime as dt,math
from pathlib import Path
from collections import defaultdict
def summarize(d):
    if d['schema']!=1 or d['basis']!='ex_date_CNY_per_unit':raise ValueError('Unknown basis')
    end=dt.date.fromisoformat(d['asof'])
    out=[]
    for code,f in d['funds'].items():
        start=dt.date.fromisoformat(f['coverage_start'])
        if start.month!=1 or start.day!=1 or start>end:raise ValueError('Invalid coverage')
        if not f['sources'] or (f['crosschecked'] and len(set(f['sources']))<2):raise ValueError('Missing evidence')
        years=defaultdict(float);counts=defaultdict(int);seen=set()
        for day,amount in f['events']:
            day=dt.date.fromisoformat(day)
            if day in seen or not start<=day<=end or isinstance(amount,bool) or not isinstance(amount,(int,float)) or not math.isfinite(amount) or amount<=0:raise ValueError('Invalid event')
            seen.add(day);years[day.year]+=amount;counts[day.year]+=1
        annual=[{'year':y,'cash_per_unit':round(years[y],8),'events':counts[y],'complete_calendar_year':y<end.year and not (code=='159399' and y==2025)} for y in range(start.year,end.year+1)]
        out.append({'code':code,'crosschecked':f['crosschecked'],'sources':f['sources'],'annual':annual,'complete_years':sum(x['complete_calendar_year'] for x in annual),'status':'historical_observation_only'})
    return {'asof':d['asof'],'status':'candidate_cash_history','rows':out}
if __name__=='__main__':
    print(json.dumps(summarize(json.loads((Path(__file__).parent/'data/cash_candidates_v60.json').read_text())),ensure_ascii=False,indent=2))
