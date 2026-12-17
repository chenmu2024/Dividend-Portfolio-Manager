"""Real browser tests using synthetic data and ephemeral local server, never a brokerage."""
import functools, http.server, json, threading, tempfile
from pathlib import Path
try:
    from playwright.sync_api import sync_playwright, expect
except ImportError as exc:
    # Installed only by .github/workflows/browser.yml. Keep unittest discover
    # importable without silently skipping the standalone browser check.
    sync_playwright = expect = None
    BROWSER_IMPORT_ERROR = exc

ROOT=Path(__file__).resolve().parent
class Server(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
def main():
    if sync_playwright is None:
        raise SystemExit(f'playwright is required for browser acceptance: {BROWSER_IMPORT_ERROR}')
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Server,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch()
            ctx=browser.new_context(viewport={'width':1280,'height':900},accept_downloads=True,timezone_id='Asia/Shanghai')
            page=ctx.new_page(); errors=[]; external=[]
            page.on('pageerror',lambda err:errors.append(str(err)))
            page.on('request',lambda req:external.append(req.url) if req.url.startswith('http') and not req.url.startswith(f'http://127.0.0.1:{server.server_port}/') else None)
            page.goto(f'http://127.0.0.1:{server.server_port}/index.html')
            expect(page.locator('h1')).to_have_text('长期收息资产管理系统')
            def tab(name):page.locator(f'#nav [data-tab="{name}"]').click()
            def field(form,name):return page.locator(f'#{form} [name="{name}"]')
            def snapshot():return page.evaluate("JSON.parse(localStorage.getItem('dividend-portfolio-v1'))")
            tab('assets');field('assetform','code').fill('TEST01');field('assetform','name').fill('Synthetic test asset')
            field('assetform','group').select_option('个股');field('assetform','price').fill('10');field('assetform','dps').fill('.5')
            page.locator('#assetform button').click();expect(page.locator('#assettable')).to_contain_text('TEST01')
            tab('trades');field('tradeform','code').select_option('TEST01');field('tradeform','qty').fill('100');field('tradeform','price').fill('10');field('tradeform','fee').fill('0')
            page.locator('#tradeform button').click()
            assert len(snapshot()['trades'])==1
            field('tradeform','code').select_option('TEST01');field('tradeform','side').select_option('sell');field('tradeform','qty').fill('101');field('tradeform','price').fill('10');field('tradeform','fee').fill('0')
            page.locator('#tradeform button').click();expect(page.locator('#notice')).to_contain_text('超过');assert len(snapshot()['trades'])==1
            tab('dividends');field('divform','code').select_option('TEST01');field('divform','amount').fill('50')
            page.locator('#divform button').click();assert len(snapshot()['divs'])==1
            page.reload();tab('trades');expect(page.locator('#tradetable')).to_contain_text('TEST01');assert len(snapshot()['trades'])==1
            tab('backup')
            with page.expect_download() as d:page.locator('#export').click()
            backup=json.loads(Path(d.value.path()).read_text(encoding='utf-8'));assert len(backup['divs'])==1
            print('PASS actual HTTP origin ledger, oversell, reload persistence, backup',flush=True)
            tab('reports')
            data={'status':'research_probe_only','source':'Synthetic <img src=x onerror=alert(1)>','rows':[{'code':'sh.600900','date':'2025-11-30','pe_ttm':10,'pb_mrq':2,'pe_ttm_percentile':.8,'pb_mrq_percentile':.5}]}
            def upload(d):page.locator('#reportfile').set_input_files({'name':'synthetic.json','mimeType':'application/json','buffer':json.dumps(d).encode()})
            before=snapshot();upload(data);expect(page.locator('#reportmsg')).to_contain_text('已导入');expect(page.locator('#reportpanels')).to_contain_text('80.00%');assert page.locator('#reportpanels img').count()==0
            data['rows'][0]['pe_ttm_percentile']=2;upload(data);expect(page.locator('#reportmsg')).to_contain_text('导入失败');expect(page.locator('#reportpanels')).to_contain_text('80.00%');assert snapshot()==before
            page.locator('#reportclear').click();expect(page.locator('#reportpanels')).to_contain_text('尚未导入')
            print('PASS report import, escaping, invalid input isolation, clear',flush=True)
            for width in (320,390,1280):
                page.set_viewport_size({'width':width,'height':844})
                for name in ('overview','assets','trades','dividends','plan','research','special','reports','backup'):
                    tab(name)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'),f'Overflow {width} {name}'
            assert not errors,errors
            assert not external,external
            print('PASS 27 viewport/tab checks; no JavaScript errors or external HTTP requests',flush=True)
            ctx.close();browser.close()
    finally:server.shutdown();server.server_close()
if __name__=='__main__':main()
