"""Bounded independent-source checks. Never publishes a production snapshot."""
import argparse
import datetime as dt
import json
import math
import re
from pathlib import Path
from zoneinfo import ZoneInfo

def numeric(x):
    try:
        v=float(x)
        return v if math.isfinite(v) else None
    except (ValueError,TypeError): return None

def normalize_sina(frame, kind):
    fields=set(frame.columns)
    code_col=next((c for c in ('代码','symbol','code') if c in fields),None)
    name_col=next((c for c in ('名称','name') if c in fields),None)
    price_col=next((c for c in ('最新价','最新价(元)','trade','price','当前价') if c in fields),None)
    if not all((code_col,name_col,price_col)): raise ValueError('Unexpected columns: '+str(list(frame.columns)))
    records=[]; seen=set()
    for r in frame.to_dict('records'):
        m=re.fullmatch(r'(?:(sh|sz|bj))?(\d{6})',str(r[code_col]).strip().lower())
        if not m: raise ValueError('Unexpected code format')
        market,c=m.groups()
        key=(market,c)
        if key in seen: raise ValueError('Duplicate market symbol')
        seen.add(key)
        price=numeric(r[price_col])
        name=str(r[name_col]).strip()
        if not name or name.lower()=='nan': raise ValueError('Missing name')
        records.append({'kind':kind,'market':market,'code':c,'name':name,'price':price if price and price>0 else None})
    minimum=3000 if kind=='stock' else 200
    if len(records)<minimum or sum(r['price'] is not None for r in records)<len(records)*.8:
        raise ValueError('Insufficient quote coverage')
    return records

def sina(kind):
    import akshare as ak
    fn=ak.stock_zh_a_spot_sina if kind=='stock' else ak.fund_etf_category_sina
    # One provider call per run, no retries on throttling.
    f=fn()
    print('Returned rows:',len(f),'columns:',list(f.columns),flush=True)
    rows=normalize_sina(f,kind)
    return {'status':'probe_only','source':'AKShare/Sina','fetched_date':today().isoformat(),'quote_date_verified':False,'scope':kind,'rows':rows,'missing':['verified trading date','valuation','financials','dividends','holdings']}

def sina_stocks_jsonp():
    """Experimental A-share quotes through a Sina JSONP endpoint.

    stock_zh_a_spot_sina's plain-HTTP count endpoint is blocked by the local
    proxy. This uses the same public endpoint as fund_etf_category_sina with
    node=hs_a. One provider call per run, no retries on throttling.
    """
    from akshare.utils import http
    url = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/jsonp.php/"
           "IO.XSRV2.CallbackList['da_yPT46_Ll7K6WD']/Market_Center.getHQNodeDataSimple")
    params = {'page': '1', 'num': '5000', 'sort': 'symbol', 'asc': '0',
              'node': 'hs_a', '[object HTMLDivElement]': 'qvvne'}
    response = http.get(url, params=params, timeout=40)
    response.raise_for_status()
    records = parse_sina_stock_jsonp(response.text)
    return {'status': 'probe_only', 'source': 'AKShare/Sina getHQNodeDataSimple (hs_a)',
            'fetched_date': today().isoformat(), 'quote_date_verified': False, 'scope': 'stock',
            'rows': records, 'missing': ['verified trading date', 'valuation', 'financials', 'dividends', 'holdings']}


def parse_sina_stock_jsonp(text):
    start, end = text.find('(['), text.rfind(')')
    if start < 0 or end <= start + 1:
        raise ValueError('Unexpected Sina JSONP payload')
    raw = json.loads(text[start + 1:end])
    if not isinstance(raw, list):
        raise ValueError('Unexpected Sina payload shape')
    records, seen = [], set()
    for row in raw:
        if not isinstance(row, dict):
            raise ValueError('Unexpected Sina row')
        m = re.fullmatch(r'(?:(sh|sz|bj))?(\d{6})', str(row.get('symbol', '')).strip().lower())
        if not m:
            raise ValueError('Unexpected code format')
        market, c = m.groups()
        if c in seen:
            raise ValueError('Duplicate market symbol')
        seen.add(c)
        name = row.get('name')
        if not isinstance(name, str) or not name.strip() or name.strip().lower() in ('nan', 'none', 'null'):
            raise ValueError('Missing name')
        name = name.strip()
        trade = row.get('trade')
        price = None if isinstance(trade, bool) else numeric(trade)
        records.append({'kind': 'stock', 'market': market, 'code': c, 'name': name,
                        'price': price if price and price > 0 else None})
    if len(records) < 3000 or sum(r['price'] is not None for r in records) < len(records) * .8:
        raise ValueError('Insufficient quote coverage')
    return records


def today(): return dt.datetime.now(ZoneInfo('Asia/Shanghai')).date()

def bs_rows(rs, expected):
    if rs.error_code!='0': raise RuntimeError('BaoStock error '+rs.error_code+': '+rs.error_msg)
    if not set(expected).issubset(rs.fields): raise ValueError('Unexpected BaoStock schema')
    out=[]
    while rs.next():
        if rs.error_code!='0': raise RuntimeError(rs.error_msg)
        row=rs.get_row_data()
        if len(row)!=len(rs.fields): raise ValueError('Malformed row')
        out.append(dict(zip(rs.fields,row)))
    if rs.error_code!='0': raise RuntimeError(rs.error_msg)
    return out

def bao():
    import baostock as bs
    login=bs.login()
    if login.error_code!='0': raise RuntimeError('BaoStock login failed: '+login.error_msg)
    end=today()-dt.timedelta(days=1)
    start=end-dt.timedelta(days=365*3+30)
    symbols=['sh.600900','sh.601398','sh.600036','sz.000333','sh.600941']
    output=[]
    try:
        for c in symbols:
            fields='date,code,close,peTTM,pbMRQ,tradestatus'
            raw=bs_rows(bs.query_history_k_data_plus(c,fields,start_date=start.isoformat(),end_date=end.isoformat(),frequency='d',adjustflag='3'),fields.split(','))
            monthly={}; dates=set()
            for row in raw:
                d=dt.date.fromisoformat(row['date'])
                if row['code']!=c or d>end or d<start or d in dates: raise ValueError('Date/symbol mismatch')
                dates.add(d)
                if row['tradestatus']!='1':continue
                v={'date':d.isoformat(),'price':numeric(row['close']),'pe_ttm':numeric(row['peTTM']),'pb_mrq':numeric(row['pbMRQ'])}
                if not v['price'] or v['price']<=0:continue
                key=d.strftime('%Y-%m')
                if key not in monthly or v['date']>monthly[key]['date']:monthly[key]=v
            hist=[v for k,v in sorted(monthly.items()) if k<end.strftime('%Y-%m')]
            if len(hist)<24: raise ValueError('Insufficient historical coverage '+c)
            print(c,'daily rows',len(raw),'monthly observations',len(hist),'latest complete month',hist[-1]['date'],flush=True)
            output.append({'code':c,'monthly':hist})
    finally: bs.logout()
    return {'status':'probe_only','source':'BaoStock unadjusted close, peTTM, pbMRQ','fetched_date':today().isoformat(),'scope':'five research stocks only','rows':output}

def main():
    p=argparse.ArgumentParser();p.add_argument('source',choices=['sina-stock','sina-stock-jsonp','sina-etf','bao']);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    if a.source=='bao': result=bao()
    elif a.source=='sina-stock-jsonp': result=sina_stocks_jsonp()
    else: result=sina(a.source.split('-')[1])
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False),encoding='utf-8')
    print('PROBE SUCCESS:',a.source,'rows:',len(result['rows']),flush=True)
if __name__=='__main__':main()
