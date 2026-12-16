import unittest,json
from pathlib import Path
from copy import deepcopy
from cash_candidates_v60 import summarize
D=json.loads((Path(__file__).parent/'data/cash_candidates_v60.json').read_text())
class Tests(unittest.TestCase):
    def test_amounts(self):
        r=next(r['annual'] for r in summarize(D)['rows'] if r['code']=='563020')
        self.assertEqual([x['cash_per_unit'] for x in r],[.042,.043,.048])
        self.assertFalse(r[-1]['complete_calendar_year'])
    def test_duplicate(self):
        d=deepcopy(D);d['funds']['563020']['events']*=2
        with self.assertRaises(ValueError):summarize(d)
    def test_future(self):
        d=deepcopy(D);d['funds']['563020']['events'].append(['2026-12-16',.01])
        with self.assertRaises(ValueError):summarize(d)
    def test_source(self):
        d=deepcopy(D);d['funds']['563020']['sources'].pop()
        with self.assertRaises(ValueError):summarize(d)
if __name__=='__main__':unittest.main()
