"""Чтение недневных входов store/ext"""
import csv,gzip,json,numpy as np; from pathlib import Path
def table(p):
    """таблица столбцами; рядом лежащий .npz (упакованный pack) читается вместо csv: память и время меньше в десять раз"""
    p=Path(p); q=p.with_name(p.name.split('.')[0]+'.npz')
    if q.exists(): z=np.load(q); return {k:(z[k].astype('datetime64[D]') if k=='date' else z[k]) for k in z.files}
    f=gzip.open(p,'rt') if p.suffix=='.gz' else open(p); r=csv.reader(f); h=next(r); z=list(zip(*r)); f.close(); o={}
    for n,v in zip(h,z):
        if n in('ticker','contract','form','t'): o[n]=np.array(v)
        elif n=='date': o[n]=np.array(v,'datetime64[D]')
        else: o[n]=np.array([float(x) if x not in('','null') else np.nan for x in v])
    return o
class Ext:
    def __init__(s,root): s.r=Path(root)/'ext'
    def series(s): return dict(np.load(s.r/'series.npz'))
    def news(s): return json.loads((s.r/'news.json').read_text())
    def forms(s): z=table(s.r/'forms.csv'); return [(t,str(d)) for t,d in zip(z['ticker'],z['date'])]
    def divs(s): z=table(s.r/'divs.csv'); return [(t,str(d),f) for t,d,f in zip(z['ticker'],z['date'],z['frac'])]
    def earn(s): z=table(s.r/'earn.csv'); return [(t,str(d),int(h)) for t,d,h in zip(z['ticker'],z['date'],z['h'])]
    def vx(s): z=table(s.r/'vx.csv'); return [(k,str(d),v) for k,d,v in zip(z['contract'],z['date'],z['settle'])]
    def hour(s): return table(s.r/'hour.csv.gz')
    def eve(s): return table(s.r/'eve.csv')
    def ins(s): return table(s.r/'ins.csv')
    def btc(s): return table(s.r/'btc.csv')
def pack(p):
    """csv → npz: числа float32, даты днями, строки — массив фиксированной ширины"""
    z=table(p); np.savez_compressed(Path(p).with_name(Path(p).name.split('.')[0]+'.npz'),**{k:(v.astype(int) if k=='date' else v.astype(np.float32) if v.dtype.kind=='f' else v) for k,v in z.items()})
