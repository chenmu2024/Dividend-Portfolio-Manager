"""Exchange-scheduled sessions for the documented research window."""
from datetime import date,timedelta
SSE_2026_CLOSURES=((1,1,3),(2,15,23),(4,4,6),(5,1,5),(6,19,21),(9,25,27),(10,1,7))
def sessions_2026(a,b):
    if a.year!=2026 or b.year!=2026 or a>b:
        raise ValueError('Outside certified calendar scope')
    return [d.isoformat() for i in range((b-a).days+1)
            if (d:=a+timedelta(days=i)).weekday()<5 and
            not any(d.month==m and lo<=d.day<=hi for m,lo,hi in SSE_2026_CLOSURES)]

# Month/day closures, inclusive. Only the final two months of 2021 are needed.
CLOSED={
 2021:(),
 2022:((101,103),(131,206),(403,405),(430,504),(603,605),(910,912),(1001,1007)),
 2023:((101,102),(121,127),(405,405),(429,503),(622,624),(929,1006)),
 2024:((101,101),(209,217),(404,406),(501,505),(610,610),(915,917),(1001,1007)),
 2025:((101,101),(128,204),(404,406),(501,505),(531,602),(1001,1008)),
 2026:tuple((100*m+lo,100*m+hi) for m,lo,hi in SSE_2026_CLOSURES),
}
def scheduled_sessions(start,end):
    a,b=map(date.fromisoformat,(start,end))
    if not date(2021,11,30)<=a<=b<=date(2026,11,30):
        raise ValueError('Outside documented window')
    out=[]
    for i in range((b-a).days+1):
        d=a+timedelta(days=i)
        if d.weekday()<5 and not any(lo<=100*d.month+d.day<=hi for lo,hi in CLOSED[d.year]):
            out.append(d.isoformat())
    return out
