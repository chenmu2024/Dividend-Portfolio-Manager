import json,tempfile,unittest,zipfile
from pathlib import Path
from local_probe_cache import store,read_input
D={'status':'probe_only','source':'AKShare/Sina','scope':'stock','fetched_date':'2026-12-15','rows':[{'code':'000001'}]}
class Tests(unittest.TestCase):
    def test_cache_idempotence(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);f=p/'probe.json';f.write_text(json.dumps(D))
            a=store(f,p/'cache','123');b=store(f,p/'cache','123')
            self.assertEqual(a['sha256'],b['sha256']);self.assertEqual(len(list((p/'cache'/'sina-stock').glob('*.manifest.json'))),1)
            self.assertFalse(a['independently_verified'])
    def test_zip_read(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'probe.zip'
            with zipfile.ZipFile(p,'w') as z:z.writestr('probe.json',json.dumps(D))
            self.assertEqual(json.loads(read_input(p)),D)
    def test_reject_unknown(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);f=p/'probe.json';f.write_text(json.dumps(dict(D,status='live')))
            with self.assertRaises(ValueError):store(f,p/'cache','123')
    def test_reject_git_cache(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/'.git').mkdir();f=p/'probe.json';f.write_text(json.dumps(D))
            with self.assertRaises(ValueError):store(f,p/'cache','123')
    def test_preserve_versions(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);f=p/'probe.json';f.write_text(json.dumps(D))
            a=store(f,p/'cache','123');f.write_text(json.dumps(dict(D,fetched_date='2026-12-16')))
            b=store(f,p/'cache','124');self.assertNotEqual(a['sha256'],b['sha256']);self.assertTrue((p/'cache'/'sina-stock'/a['file']).exists())
if __name__=='__main__':unittest.main()
