"""Local-only immutable research probe cache. Not a production market snapshot."""
import argparse, datetime as dt, hashlib, json, os, tempfile, zipfile
from pathlib import Path

MAX_BYTES=32*1024*1024

def read_input(path):
    if path.suffix.lower()=='.zip':
        with zipfile.ZipFile(path) as z:
            candidates=[x for x in z.infolist() if not x.is_dir() and Path(x.filename).name in ('probe.json','financial-probe.json','valuation-probe.json')]
            if len(candidates)!=1 or candidates[0].file_size>MAX_BYTES:raise ValueError('Unexpected probe archive')
            with z.open(candidates[0]) as f:raw=f.read(MAX_BYTES+1)
    else:
        with path.open('rb') as f:raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError('Probe too large')
    return raw

def classify(d):
    if not isinstance(d,dict) or d.get('status') not in ('probe_only','research_probe_only'):raise ValueError('Only research probe data supported')
    source=d.get('source','')
    if not isinstance(source,str) or not isinstance(d.get('rows'),list) or not d['rows']:raise ValueError('Missing source or rows')
    if source=='AKShare/Sina' and d.get('scope') in ('stock','etf'):return 'sina-'+d['scope']
    if source=='BaoStock' and 'security_master_count' in d:return 'bao-financial'
    if source.startswith('BaoStock unadjusted close, peTTM, pbMRQ'):
        return 'bao-valuation-report' if d['status']=='research_probe_only' else 'bao-history'
    raise ValueError('Unknown probe type')

def atomic(path, data):
    fd,name=tempfile.mkstemp(dir=path.parent,prefix='.tmp-')
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)

def store(path, root, run_id):
    if not str(run_id).isascii() or not str(run_id).isdigit():raise ValueError('GitHub run ID required')
    raw=read_input(path);d=json.loads(raw);kind=classify(d)
    digest=hashlib.sha256(raw).hexdigest()
    root=root.expanduser().resolve()
    # No accidental cache inside a Git checkout.
    if any((p/'.git').exists() for p in [root,*root.parents]):raise ValueError('Cache must be outside a Git repository')
    folder=root/kind;folder.mkdir(parents=True,exist_ok=True)
    target=folder/(digest+'.json')
    if target.exists():
        if hashlib.sha256(target.read_bytes()).hexdigest()!=digest:raise ValueError('Corrupt cached copy')
    else:atomic(target,raw)
    record={'status':'local_probe_only','kind':kind,'sha256':digest,'file':target.name,'run_id':str(run_id),'source':d['source'],'rows':len(d['rows']),'imported_at':dt.datetime.now(dt.timezone.utc).isoformat(),'source_date':d.get('fetched_date'),'independently_verified':False}
    manifest=folder/(digest+'-'+str(run_id)+'.manifest.json')
    if not manifest.exists():atomic(manifest,json.dumps(record,ensure_ascii=False,indent=2).encode())
    return record

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path);p.add_argument('--run-id',required=True)
    p.add_argument('--cache-dir',type=Path,default=Path.home()/'.dividend-portfolio'/'research-probes')
    a=p.parse_args();print(json.dumps(store(a.input,a.cache_dir,a.run_id),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
