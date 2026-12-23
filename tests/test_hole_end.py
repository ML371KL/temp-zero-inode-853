"""Потерян последний торговый день месяца (или день накануне экс-даты): выход сделки сдвинулся бы на день раньше. Такое наблюдение ждёт сборки дня, а не уходит в дневник навсегда."""
import datetime as dt, os, sys, tempfile, unittest
from pathlib import Path
H = Path(__file__).resolve().parents[1]; os.environ.setdefault('S853_STATE', tempfile.mkdtemp()); sys.path[:0] = [str(H / 'ops'), str(H / 'engine')]
import numpy as np
import run


class HoleAtTheEnd(unittest.TestCase):
    def kept(self, k, holes):
        """дни наблюдений, которые дошли бы до записи; в хранилище нет потерянного дня"""
        D = np.array([d for d in ('2026-11-23', '2026-11-24', '2026-11-25', '2026-11-27', '2026-12-01', '2026-12-02')], 'datetime64[D]'); got = []
        z = dict(t=np.arange(len(D)), y=np.zeros(len(D)), n=np.ones(len(D)), open=None)
        run.wait_for([dt.date.fromisoformat(h) for h in holes], [], lambda out, k, D, w, al: got.extend(str(D[t]) for t in w['t']))(None, k, D, z, None); return got

    def test_day_before_the_hole_waits(self):
        for k in ('bonds', 'rebal', 'exdiv'):
            self.assertNotIn('2026-11-27', self.kept(k, ['2026-11-30']), k)
            self.assertIn('2026-11-25', self.kept(k, ['2026-11-30']), k)

    def test_others_are_not_held(self):
        for k in ('peers', 'ins', 'adr'):
            self.assertIn('2026-11-27', self.kept(k, ['2026-11-30']), k)

    def test_no_hole_no_wait(self):
        self.assertEqual(len(self.kept('bonds', [])), 6)


if __name__ == '__main__':
    unittest.main()
