"""Дневник вперёд. Запись делается ДО события, получает отпечаток, отметку времени двух независимых служб (RFC 3161) и больше не меняется; результат — отдельным файлом потом.
ledger/ГГГГ-ММ-ДД/<правило>-<вход>.json — запись; рядом .tsr — отметки; chain.jsonl — цепочка: каждая строка содержит отпечаток предыдущей, поэтому запись нельзя вставить задним числом или вынуть.
Опоздала запись или нет, решает не наше поле «создано», а время службы: позже срока — late, в честный счёт не идёт.
Время засчитывается, только если подпись службы сошлась с её корневым сертификатом (tsa-roots.pem): отметку с любым временем может нарисовать кто угодно, подписать — только служба."""
import json,hashlib,os,subprocess,datetime as dt,urllib.request; from pathlib import Path
ROOTS=os.environ.get('S853_TSA_ROOTS') or str(Path(__file__).resolve().parent/'tsa-roots.pem')
TSA=(('digicert','http://timestamp.digicert.com'),('freetsa','https://freetsa.org/tsr'))
canon=lambda o: json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()        # NaN в записи остался бы навсегда и остановил бы страницу: лучше отказ
sha=lambda b: hashlib.sha256(b).hexdigest()
class Diary:
    def __init__(s,root): s.r=Path(root); s.r.mkdir(parents=True,exist_ok=True); s.c=s.r/'chain.jsonl'
    def tail(s): return json.loads(s.c.read_text().splitlines()[-1])['h'] if s.c.exists() and s.c.stat().st_size else '0'*64
    def _link(s,kind,path,b):
        p=s.tail(); r=dict(k=kind,f=str(path.relative_to(s.r)),d=sha(b),p=p); r['h']=sha(canon(r))
        with s.c.open('a') as f: f.write(json.dumps(r,ensure_ascii=False)+'\n'); f.flush(); os.fsync(f.fileno())
        return r
    def lines(s): return [json.loads(l) for l in s.c.read_text().splitlines()] if s.c.exists() else []
    def lose(s,names):
        """записи, пропавшие вместе с сервером: их строки в открытой цепочке есть, а файлов больше нет. Об этом говорит сама цепочка"""
        for n in names: s._link('lost',s.r/n,b'')
    def strays(s):
        """файлы записей и итогов, которых нет в цепочке: прогон оборвался между файлом и строкой либо файл подложен"""
        K={r['f'] for r in s.lines()}; return [p for p in sorted(s.r.glob('*/*.json')) if str(p.relative_to(s.r)) not in K]
    def intent(s,rule,version,code,entry,exit,cutoff,items,inputs,note='',now=None,stamp=True):
        """entry, exit — даты; cutoff — срок подачи заявки (ISO с поясом); items — [[бумага, сторона, доля или $, ожидаемый ход]]; inputs — отпечатки входных файлов"""
        now=now or dt.datetime.now(dt.timezone.utc); o=dict(rule=rule,version=version,code=code,entry=entry,exit=exit,cutoff=cutoff,items=items,inputs=inputs,note=note,created=now.isoformat(timespec='seconds')); p=s.r/entry/f'{rule}.json'; p.parent.mkdir(exist_ok=True)
        if p.exists(): raise FileExistsError(f'{p}: запись уже есть и не переписывается')
        b=canon(o); p.write_bytes(b); s._link('intent',p,b); return p,(s.stamp(p) if stamp else [])
    def stamp(s,p):
        """отметки времени; без связи запись остаётся, отметка ставится позже — тогда она честно покажет опоздание"""
        q=p.with_suffix('.tsq'); subprocess.run(['openssl','ts','-query','-data',str(p),'-sha256','-cert','-out',str(q)],check=True,capture_output=True); o=[]
        for n,u in TSA:
            f=p.with_suffix(f'.{n}.tsr')
            if f.exists(): continue             # первая отметка — самая ранняя: её не заменяем никогда
            try:
                f.write_bytes(urllib.request.urlopen(urllib.request.Request(u,data=q.read_bytes(),headers={'Content-Type':'application/timestamp-query'}),timeout=20).read()); t=s.time(f)
                if not s.signed(p,f): raise ValueError('подпись службы не сошлась')
                o.append((n,t))
            except (OSError,ValueError) as e: f.unlink(missing_ok=True); o.append((n,None))
        q.unlink(); return o
    @staticmethod
    def time(f):
        """время службы и отпечаток из отметки"""
        t=subprocess.run(['openssl','ts','-reply','-in',str(f),'-text'],capture_output=True,text=True).stdout; w=[l.split(':',1)[1].strip() for l in t.splitlines() if l.startswith('Time stamp:')]
        if not w: raise ValueError('нет отметки')
        w=w[0].replace(' GMT',''); w=' '.join(w.split()); m,d,h,y=w.split(' '); return dt.datetime.strptime(f'{m} {d} {h.split(".")[0]} {y}','%b %d %H:%M:%S %Y').replace(tzinfo=dt.timezone.utc)
    @staticmethod
    def signed(p,f):
        """отметка f подписана настоящей службой именно под записью p"""
        return subprocess.run(['openssl','ts','-verify','-data',str(p),'-in',str(f),'-CAfile',ROOTS],capture_output=True).returncode==0
    def sealed(s,p):
        """самое раннее время, которое подтвердила настоящая служба; None — ни одной верной отметки"""
        return min((s.time(f) for f in p.parent.glob(p.stem+'.*.tsr') if s.signed(p,f)),default=None)
    @staticmethod
    def imprint(f):
        """отпечаток, под которым подписалась служба"""
        t=subprocess.run(['openssl','ts','-reply','-in',str(f),'-text'],capture_output=True,text=True).stdout; o='';g=False
        for l in t.splitlines():
            if l.startswith('Message data'): g=True; continue
            if g:
                if ' - ' not in l: break
                o+=''.join(c for c in l.split(' - ',1)[1][:48] if c in '0123456789abcdef')
        return o[:64]
    def result(s,rule,entry,data): p=s.r/entry/f'{rule}.result.json'; b=canon(data); (_ for _ in ()).throw(FileExistsError(p)) if p.exists() else None; p.write_bytes(b); s._link('result',p,b); return p
    def status(s,p):
        """ok — отмечено до срока; late — позже; unstamped — отметки нет"""
        t=s.sealed(p); return 'unstamped' if t is None else 'ok' if t<=dt.datetime.fromisoformat(json.loads(p.read_bytes())['cutoff']) else 'late'
    def verify(s,signatures_since=''):
        """цепочка цела, файлы не тронуты и все на учёте, службы подписали именно эти отпечатки. Подписи по корневым сертификатам проверяются у записей со дня signatures_since: их тысячи, каждый день достаточно свежих. Возвращает список нарушений"""
        E=[(-1,'файл мимо цепочки: '+str(p.relative_to(s.r))) for p in s.strays()]; p='0'*64; L={r['f'] for r in s.lines() if r['k']=='lost'}
        for i,l in enumerate(s.c.read_text().splitlines() if s.c.exists() else []):
            r=json.loads(l); h=r.pop('h'); f=s.r/r['f']
            if r['p']!=p or sha(canon(r))!=h: E.append((i,'цепочка разорвана'))
            if not f.exists(): E+=[(i,'файла нет: '+r['f'])] if r['f'] not in L else []
            elif sha(f.read_bytes())!=r['d']: E.append((i,'файл изменён: '+r['f']))
            elif r['k']=='intent':
                for x in f.parent.glob(f.stem+'.*.tsr'):
                    if s.imprint(x)!=r['d']: E.append((i,'отметка не от этого файла: '+x.name))
                    elif r['f'][:10]>=signatures_since and not s.signed(f,x): E.append((i,'подпись службы не сошлась: '+r['f'][:10]+'/'+x.name))
            p=h
        return E
