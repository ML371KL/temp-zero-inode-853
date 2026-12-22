"""Когда у правила следующее событие: вход и выход по календарю биржи. now — последний закрытый торговый день."""
import datetime as dt, cal
def _month(d): return d.year,d.month
def nextm(y,m): return (y+(m==12),m%12+1)
def window(now,a,b,after=0):
    """ближайшее окно вокруг последнего дня месяца: вход на закрытии дня a от него, выход на закрытии дня b; вход строго позже now"""
    y,m=_month(now)
    for _ in range(3):
        e=cal.last_of_month(y,m); i=cal.shift(e,a) if a else e; j=cal.shift(e,b) if b else e
        if i>now: return i,j
        y,m=nextm(y,m)
def nexts(now,news,vix,vix3m,pay):
    """{правило: (вход, выход, слова)}"""
    n=cal.nxt(now); D={}; every=lambda w: (n,n,w)
    for k in('peers','report','ssr','traps','hot_s'): D[k]=every('каждый торговый день')
    D['ins']=every('каждый торговый день'); D['adr']=(n,cal.nxt(n),'каждую ночь'); D['hot_n']=(n,cal.nxt(n),'каждую ночь'); D['cef']=every('позиции пересматриваются каждый день'); D['funds']=every('каждый день'); D['ibit']=every('вечер после падения'); D['s1a']=every('по новым заявкам SEC'); D['exdiv']=every('по объявленным выплатам')
    a=window(now,-2,1); D['turn']=(*a,'покупка на закрытии, продажа на закрытии'); a=window(now,-5,0); D['rebal']=(*a,'последние пять дней месяца'); a=window(now,-4,0); D['bonds']=(*a,'последние четыре дня месяца'); a=window(now,0,10); D['prefs']=(*a,'покупка на закрытии последнего дня месяца')
    f=[cal.last_of_month(*_month(now)),cal.last_of_month(*nextm(*_month(now)))]+[x if cal.is_open(x) else cal.shift(x,-1) for x in(cal.third_friday(y,m) for y in(now.year,now.year+1) for m in(3,6,9,12))]; s=min(x for x in f if x>now); D['flow']=(cal.nxt(s),cal.shift(s,5),'после дня больших потоков')
    q=sorted({dt.date.fromisoformat(d) for k in('FOMC','NFP','CPI','GDP') for d in news[k]}|{cal.nxt(cal.last_of_month(*_month(now))),cal.nxt(cal.last_of_month(*nextm(*_month(now))))}); s=min(x for x in q if cal.shift(x,-1)>now); D['news']=(cal.shift(s,-1),s,'ночь перед новостью')
    w=n
    while (cal.nxt(w)-w).days<3: w=cal.nxt(w)
    D['weekend']=(w,cal.nxt(w),'если VIX ниже трёхмесячного'); D['gaps']=(n if pay else None,n if pay else None,'день паники' if pay else 'только в дни паники: VIX от 25'); D['vix']=(None,None,'когда фьючерс дешевле прогноза'); return D
