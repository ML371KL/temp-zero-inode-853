import sys,unittest,tempfile,json; from pathlib import Path; sys.path.insert(0,str(Path(__file__).resolve().parents[1])); from diary import *
class T(unittest.TestCase):
    def setUp(s): s.d=Diary(tempfile.mkdtemp()); s.a=dict(version='1',code='x',exit='2027-01-04',cutoff='2099-01-01T00:00:00+00:00',items=[['PCEF',1,.2,None]],inputs={})
    def test_chain(s):
        p,_=s.d.intent('turn',entry='2026-12-29',stamp=False,**s.a); s.d.intent('bonds',entry='2026-12-24',stamp=False,**s.a); s.d.result('turn','2026-12-29',{'x':.01}); s.assertEqual(s.d.verify(),[]); s.assertEqual(s.d.status(p),'unstamped')
        with s.assertRaises(FileExistsError): s.d.intent('turn',entry='2026-12-29',stamp=False,**s.a)
        p.write_bytes(p.read_bytes().replace(b'PCEF',b'YYYY')); s.assertIn('файл изменён',s.d.verify()[0][1])
    def test_removed_line(s):
        for r in('a','b','c'): s.d.intent(r,entry='2026-12-24',stamp=False,**s.a)
        L=s.d.c.read_text().splitlines(); s.d.c.write_text('\n'.join([L[0],L[2]])+'\n'); s.assertTrue(any('цепочка' in e[1] for e in s.d.verify()))
if __name__=='__main__': unittest.main()
