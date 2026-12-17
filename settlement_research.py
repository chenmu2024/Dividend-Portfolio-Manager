
"""Read-only settlement-date research, separate from the default ex-date CLI."""
from __future__ import annotations

import argparse
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from settlement_sse_calendar import scheduled_sessions

SCHEMA = 'dpm-settlement-research/1'
MODEL = 'payout_date_self_reinvestment'
SUMMARY = Path(__file__).parent / 'data' / 'settlement_research_snapshot.json'
WINDOW = ('2021-11-30','2026-06-30')
FUNDS = ('512890','511010')
SOURCE_SHA256 = {
    '511010':'66e94d5ed97c81d5622d0f3fbcf63310606447c5ddf33a0a186c4b8bc318ecae',
    '512890':'9f59f81c98cb30bf33c460de78346310b465d6a606ffc1435fea47280b661ecf',
}
EVENTS = {
    '511010':(
        ('2025-09-23','2025-09-26','1.45'),
        ('2025-12-26','2025-12-31','0.6542'),
        ('2026-03-25','2026-03-30','0.5715'),
        ('2026-06-25','2026-06-30','0.8144'),
    ),
    '512890':(),
}
CAPITAL = Decimal('10000')
CN = ZoneInfo('Asia/Shanghai')

def snapshot(selected=None):
    report = json.loads(SUMMARY.read_text(encoding='utf-8'))
    reports = report.get('reports', [])
    if (report.get('schema') != SCHEMA or report.get('model') != MODEL or
            [r['id'] for r in reports] != ['verified-1109','provisional-1212'] or
            [r['status'] for r in reports] != ['verified_short_window','provisional'] or
            any(r['funds']!=list(FUNDS) or r['evidence']['complete_five_year'] is not False for r in reports)):
        raise ValueError('Unexpected settlement research summary schema, model or verification labels')
    if selected is not None:
        names = {'1109':'verified-1109','1212':'provisional-1212'}
        if selected not in names: raise ValueError('Unknown settlement research window')
        report['reports'] = [r for r in reports if r['id']==names[selected]]
    return report

def read_nav(folder, code, days):
    path = folder / f'nav_{code}.js'
    with path.open('rb') as source:
        raw = source.read(2_000_001)
    if len(raw)>2_000_000 or sha256(raw).hexdigest()!=SOURCE_SHA256[code]:
        raise ValueError(f'{code}: local snapshot does not match the audited SHA-256; no calculation')
    match = re.search(r'var Data_netWorthTrend\s*=\s*(\[.*?\]);',raw.decode('utf-8'),re.S)
    if not match: raise ValueError(f'{code}: audited NAV series is missing')
    expected=set(days)
    nav={}
    growth={}
    ex_amount = {ex:Decimal(amount) for ex,pay,amount in EVENTS[code]}
    for row in json.loads(match[1],parse_float=Decimal):
        d=datetime.fromtimestamp(int(row['x'])/1000,CN).date().isoformat()
        if d not in expected:continue
        n=Decimal(row['y'])
        g=row['equityReturn']
        if d in nav or not n.is_finite() or n<=0 or g is None or not Decimal(g).is_finite():
            raise ValueError(f'{code}: duplicate, missing or invalid NAV or growth on {d}')
        nav[d]=n
        growth[d]=Decimal(g)/100
    if set(nav)!=expected or any(ex not in nav or pay not in nav or ex>pay for ex,pay,_ in EVENTS[code]):
        raise ValueError(f'{code}: NAV dates or payout events do not match the audited calendar')
    for prior,day in zip(days,days[1:]):
        model=(nav[day]+ex_amount.get(day,Decimal(0)))/nav[prior]-1
        if abs(model-growth[day])>Decimal('.00012'):
            raise ValueError(f'{code}: unreconciled NAV/cash on {day}')
    return nav

def run_model(nav,days,equity_weight,reinvest):
    w=Decimal(equity_weight)/100
    units={FUNDS[0]:CAPITAL*w/nav[FUNDS[0]][days[0]],FUNDS[1]:CAPITAL*(1-w)/nav[FUNDS[1]][days[0]]}
    slots={(code,ex):(pay,Decimal(amount)) for code in FUNDS for ex,pay,amount in EVENTS[code]}
    cash=receivable=Decimal(0)
    ledger={}
    peak=CAPITAL
    worst=Decimal(0)
    for day in days[1:]:
        # Measure ex-date entitlement before any same-day purchases from prior distributions.
        for code in FUNDS:
            entry=slots.get((code,day))
            if entry is not None:
                pay,amount=entry
                accrued=units[code]*amount
                receivable+=accrued
                ledger[(code,pay)]=ledger.get((code,pay),Decimal(0))+accrued
        for code in FUNDS:
            paid=ledger.pop((code,day),Decimal(0))
            receivable-=paid
            if reinvest:units[code]+=paid/nav[code][day]
            else:cash+=paid
        value=cash+receivable+sum(units[code]*nav[code][day] for code in FUNDS)
        peak=max(peak,value)
        worst=max(worst,1-value/peak)
    if ledger or receivable:raise ValueError('Unexpected unpaid distribution in the audited short-window replay')
    return {'ending_value':f'{value:.2f}','max_drawdown_percent':f'{worst*100:.4f}'}

def replay_verified_1109(folder):
    output=snapshot('1109')
    report=output['reports'][0]
    days=scheduled_sessions(*WINDOW)
    if len(days)!=1109 or list(WINDOW)!=[report['start'],report['end']] or len(days)!=report['sessions']:
        raise ValueError('Unexpected calendar or fixed snapshot boundary')
    nav={code:read_nav(folder,code,days) for code in FUNDS}
    cases=[{'equity_weight':w,'keep_cash':run_model(nav,days,w,False),'self_reinvest':run_model(nav,days,w,True)}
           for w in (50,70)]
    if cases!=report['scenarios']:raise ValueError('Source replay does not match the reviewed short-window snapshot')
    report['scenarios']=cases
    report['evidence']['calculation']='recomputed_from_matching_private_cache'
    return output

def main(argv=None):
    p=argparse.ArgumentParser(description='Settlement-date research; distinct from the default ex-date CLI.')
    option=p.add_mutually_exclusive_group(required=True)
    option.add_argument('--settlement-snapshot',choices=['1109','1212'],help='export previously reviewed summary only')
    option.add_argument('--settlement-replay-1109',type=Path,metavar='PRIVATE_DIRECTORY',help='verify and replay from the known private 1109 NAV caches')
    args=p.parse_args(argv)
    try:
        report=(snapshot(args.settlement_snapshot) if args.settlement_snapshot
                else replay_verified_1109(args.settlement_replay_1109))
    except (OSError,ValueError,ArithmeticError,KeyError,TypeError) as err:
        p.exit(1,f'Settlement research unavailable: {err}\n')
    print(json.dumps(report,ensure_ascii=False,allow_nan=False))

if __name__=='__main__':main()
