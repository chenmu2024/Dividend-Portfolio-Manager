
"""Offline regressions for the separate settlement-date research CLI."""
import json
import os
from pathlib import Path
import subprocess
import sys
from decimal import Decimal
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

import settlement_research as s

CLI = Path(__file__).with_name('portfolio_daily_v74.py')

def run(*args):
    return subprocess.run([sys.executable,'-B',str(CLI),*args],capture_output=True,text=True)

class SettlementCLI(TestCase):
    def test_five_year_is_fixed_and_provisional(self):
        result=run('--settlement-snapshot','1212')
        self.assertEqual(result.returncode,0,result.stderr)
        report=json.loads(result.stdout)['reports'][0]
        self.assertEqual((report['id'],report['status'],report['sessions']),('provisional-1212','provisional',1212))
        self.assertEqual(report['evidence']['calculation'],'fixed_published_summary')
        self.assertIs(report['evidence']['complete_five_year'],False)
        self.assertNotIn('nav',report)
        self.assertNotIn('cases',report)

    def test_short_window_label_is_distinct(self):
        result=run('--settlement-snapshot','1109')
        self.assertEqual(result.returncode,0,result.stderr)
        report=json.loads(result.stdout)['reports'][0]
        self.assertEqual((report['status'],report['end'],report['sessions']),('verified_short_window','2026-06-30',1109))
        self.assertEqual(report['evidence']['scope'],'verified_short_window')
        self.assertEqual(report['evidence']['calculation'],'fixed_published_summary')

    def test_conflicting_ex_dates_and_replay_are_rejected(self):
        for args in (('--settlement-snapshot','1212','--start','2026-04-14','--end','2026-04-17'),
                     ('--settlement-snapshot','1109','--settlement-replay-1109','.')):
            with self.subTest(args=args):
                result=run(*args)
                self.assertEqual(result.returncode,2,result.stderr)
                self.assertEqual(result.stdout,'')

    def test_missing_and_mismatched_raw_cache_are_rejected_without_fallback(self):
        with TemporaryDirectory() as d:
            missing=run('--settlement-replay-1109',d)
            self.assertEqual(missing.returncode,1)
            self.assertEqual(missing.stdout,'')
            (Path(d)/'nav_512890.js').write_text("not an audited cache",encoding='utf-8')
            changed=run('--settlement-replay-1109',d)
            self.assertEqual(changed.returncode,1)
            self.assertEqual(changed.stdout,'')
            self.assertIn('does not match the audited SHA-256',changed.stderr)

    def test_synthetic_cash_arrives_after_ex_date(self):
        a,b,c,d=('2026-04-13','2026-04-14','2026-04-15','2026-04-16')
        days=(a,b,c,d)
        nav={s.FUNDS[0]:dict.fromkeys(days,Decimal(100)),s.FUNDS[1]:dict(zip(days,map(Decimal,(100,99,100,102))))}
        data={s.FUNDS[1]:((b,c,'1'),),s.FUNDS[0]:()}
        with mock.patch.object(s,'EVENTS',data):
            self.assertEqual(s.run_model(nav,days,50,False),{'ending_value':'10150.00','max_drawdown_percent':'0.0000'})
            self.assertEqual(s.run_model(nav,days,50,True),{'ending_value':'10151.00','max_drawdown_percent':'0.0000'})

    def test_real_private_cache_if_supplied(self):
        folder=os.environ.get('DPM_PRIVATE_1109_CACHE')
        if not folder:self.skipTest('The source snapshot is not redistributed')
        result=run('--settlement-replay-1109',folder)
        self.assertEqual(result.returncode,0,result.stderr)
        seen=json.loads(result.stdout)
        self.assertEqual(seen['reports'][0]['evidence']['calculation'],'recomputed_from_matching_private_cache')
        self.assertEqual(seen['reports'][0]['scenarios'],s.snapshot('1109')['reports'][0]['scenarios'])
