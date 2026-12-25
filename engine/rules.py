"""Реестр правил: номер версии, что считать, как называется и что о нём сказать. Постоянные величины (опора, шум, издержки) — в rules.json, их пишет freeze.py один раз на версию.
Каждая функция возвращает dict: t — день выхода, y — ход наблюдения до издержек (доля на вложенный доллар), n — сделок в наблюдении; g, c — деньги книги по дням до издержек и сами издержки, q — деньги, вошедшие в сделки (всё — доля счёта $100 тыс.); ev — отдельные сделки для показа.

Правила, которые входят на закрытии, отбирают бумаги по снимку 15:40: цену закрытия в этот час ещё не знают. Дни до первого снимка посчитаны по закрытию и поправлены (LATE, _asof)."""
import json,numpy as np; from pathlib import Path
import measure as ms,sig_day as sd,sig_adr as sa,sig_fund as sf,sig_evt as se,sig_hot as sh,sig_ins as si
VERSION='1.1.0'; M=Path(__file__).resolve().parent/'models'
def _multi(c,E,wide=None,sub=False,mk='oc',beta=0.,hold=1):
    """много бумаг в день: мера дня и книга. sub — вычесть ход средней бумаги набора (поле v), beta — поправка на ход IWM, hold — дней в сделке"""
    g=np.ones(len(E['t']),bool) if wide is None else wide; y=E['x']-(E['v'] if sub else 0); v=np.full(len(y),.045) if sub else E['v']; u,m,n,s2=ms.day(E['t'][g],y[g],v[g],hold=hold); m=m-beta*{'oc':c.ioc,'on':c.ion,'cc':c.icc}[mk][u]; xb=E['xb'] if 'xb' in E else E['x']; return dict(t=u,y=m,n=n,s2=s2,g=np.bincount(E['t'],E['q']*xb/1e5,c.T),c=np.bincount(E['t'],E['q']*E['c']/1e5,c.T),q=np.bincount(E['t'],E['q']/1e5,c.T),ev=E,wide=g)
def _rows(c,R,cost,size=1.,gross=None):
    """одно наблюдение — одно событие. cost — издержки круга, size — доля счёта"""
    t=R[:,1].astype(int); co=np.broadcast_to(cost,(len(R),)); gr=R[:,2] if gross is None else gross; return dict(t=t,y=R[:,2],n=R[:,4],s2=None,g=np.bincount(t,size*gr,c.T),c=np.bincount(t,size*co,c.T),q=np.bincount(t,np.broadcast_to(size,(len(R),)),c.T),ev=dict(t0=R[:,0].astype(int),t=t,x=R[:,2]))
def _day(c,z): g=np.isfinite(z['x']); return dict(t=np.flatnonzero(g),y=z['x'][g],n=z['n'][g],s2=None,g=z['pg'],c=z['pc'],q=z['pq'],ev=None,now=z.get('now'))
# у этих правил книга торгует не те бумаги, по которым меряется сила: её сделки — второй ключ к слову, не видны они — не виден и эффект (strength.run). Число — доля счёта на одну сделку: по ней из денег дня видно, сколько их было
OWN=dict(peers=.05)
# поправка «отбор по закрытию → отбор за полчаса до него»: y — вычесть из меры, g, c, q — умножить ход, издержки и оборот книги; decide — за сколько дней до выхода принимают решение.
# Измерено на часовых ценах 26.01.2024–14.08.2026 (v11/lab c02–c07). Для этих дней у АДР и горячих разница своя на каждый день — models/late.npz; числа ниже — для более ранних.
# АДР: потеря 3,0 ± 0,7 из 9,8 цента; до 2024 года это 2,9 (если она пропорциональна волатильности бумаг) … 4,6 (если самому эффекту), взята середина. loc — книга с заявкой LOC (порог по цене закрытия) против книги по закрытию.
LATE=dict(adr=dict(y=3.7e-4,g=.72,c=1.,q=1.,decide=1,loc=(1.054,1.124)),hot_n=dict(y=2.65e-4,g=.84,c=.94,q=.97,decide=1),prefs=dict(y=12e-4,g=.34,c=.45,q=.45,decide=10))
def _asof(c,k,o,_d={}):
    """мера и деньги правила k такими, какими их дал бы отбор до закрытия. Дни со снимком уже посчитаны по нему и не трогаются; у остальных разница вычитается"""
    if not _d: _d.update(np.load(M/'late.npz'))
    L=LATE[k]; h=L['decide']; t=np.arange(c.T); snap=np.zeros(c.T,bool); snap[[i+h for i in c.S.snap if i+h<c.T]]=True; f=lambda n: np.full(c.T,n,float); dy=f(L['y']); K={n:f(L[n]) for n in 'gcq'}; A={n:f(0.) for n in 'gcq'}
    if k in _d: Z=_d[k]; i=np.searchsorted(c.D.astype(int),Z[:,0].astype(int)); w=(i<c.T)&(c.D.astype(int)[np.minimum(i,c.T-1)]==Z[:,0]); i=i[w]; dy[i]=Z[w,1]; [K[n].__setitem__(i,1.) for n in 'gcq']; [A[n].__setitem__(i,Z[w,m]) for m,n in((2,'g'),(3,'c'),(4,'q'))]
    dy[snap]=0.; o['g0'],o['c0']=o['g'],o['c']; o['y']=o['y']-dy[o['t']]
    for n in 'gcq': x=o[n]*K[n]-A[n]; x=np.maximum(x,0) if n!='g' else x; o[n]=np.where(snap|(o[n]==0),o[n],x)
    return o
def turn(c,X): R=sf.turn(c); return _rows(c,R,12e-4,gross=R[:,3]+12e-4)
def flow(c,X): R=se.flow(c); return _rows(c,R,R[:,2]-R[:,3]*2,size=.5)
def news(c,X): R=sf.news(c,X.series(),X.news()); return _rows(c,R,3.2e-4)
def rebal(c,X): R=sf.rebal(c,X.series()); return _rows(c,R,R[:,2]-R[:,3])
def bonds(c,X): R=sf.bonds(c,X.series()); return _rows(c,R,R[:,2]-R[:,3])
def prefs(c,X): R=sf.prefs(c); return _asof(c,'prefs',_rows(c,R,60e-4,size=np.minimum(3000*R[:,4],90000)/1e5))
def vix(c,X): R,pn,pr=sf.vix(c,X.series(),X.vx()); o=_rows(c,R,R[:,2]-R[:,3]); o['now']=float(pr[-1]); return o
def weekend(c,X): R,_=sf.weekend(c,X.series(),('WPUT','PUT')); return _rows(c,R,np.nan)
def ibit(c,X): return _rows(c,se.evening(c,X.eve()),6.2e-4)
def ins(c,X): Z=si.build(c,X.ins()); return _multi(c,si.ins(c,Z,si.pred(c,Z,json.load(open(M/'ins.json')))),beta=.06)
def hots(c,X,_m={}):
    k=(id(c.S),c.T)
    if k not in _m: _m.clear(); _m[k]=sh.hot(c,np.load(M/'hot.npz'))
    return _m[k]
def peers(c,X):
    """мера — все отставшие соседи всех заметных скачков (sd.near), книга — простое правило C1 (sd.peers). Общих бумаг у них мало, поэтому в слово идут и сами сделки C1 (OWN)"""
    o=_multi(c,sd.near(c)); b=_multi(c,sd.peers(c)); o.update(g=b['g'],c=b['c'],q=b['q'],ev=b['ev']); return o
def adr(c,X): E=sa.adr(c,json.load(open(M/'adr.json'))); return _asof(c,'adr',_multi(c,E,wide=E['e']>0))
def report(c,X): return _multi(c,se.report(c,X.earn()))
def ssr(c,X): return _multi(c,sd.ssr(c),beta=-.37)
def gaps(c,X): return _multi(c,sd.gaps(c,sf.series(c,X.series(),'VIX')))
def traps(c,X): return _multi(c,se.traps(c,X.hour()),beta=-.23)
def s1a(c,X): return _multi(c,se.s1a(c,X.forms()),hold=10)
def exdiv(c,X): return _multi(c,se.exdiv(c,X.divs()),hold=5)
def hot_n(c,X): E=hots(c,X)[0]; return _asof(c,'hot_n',_multi(c,E,wide=E['e']>0,sub=True,mk='on',beta=.12))
def hot_s(c,X): E=hots(c,X)[1]; return _multi(c,E,wide=E['e']>0,sub=True,beta=-.14)
def cef(c,X): return _day(c,sf.cef(c))
def funds(c,X): z=_day(c,sf.funds(c)); z['y']=z['y']+.13*c.icc[z['t']]; return z
# порядок — порядок на странице; группы: best — лучшие, wait — ждут данных, gone — провалили закрытые месяцы
R=[
('peers',peers,'best','Соседи','Компания резко изменилась в цене за ночь — родственные бумаги отстают и догоняют днём','Открытие → закрытие','день'),
('ins',ins,'best','Инсайдеры, вторая книга','Покупки руководителей, которые бот 840 не взял: рост на следующий день','Открытие → закрытие','день'),
('adr',adr,'best','Ночь иностранных акций','Акции, чей дом уже закрыт, к вечеру в США сдвигаются слишком далеко и ночью возвращаются','Закрытие → открытие','ночь'),
('report',report,'best','Утро после отчёта','Бумаги, которые после прошлых отчётов взлетали, наутро после нового отчёта падают; слабые — растут','Открытие → закрытие','день'),
('cef',cef,'best','Дешёвые фонды против дорогих','Закрытые фонды, упавшие ниже цены своих активов, догоняют дорогие','Недели, пара сторон','день'),
('turn',turn,'best','Стык месяцев','Фонды закрытых фондов растут три дня вокруг конца месяца','Закрытие → закрытие, 3 дня','месяц'),
('rebal',rebal,'best','Перебалансировка','В последние пять дней месяца большие портфели продают то, что обогнало, и покупают отставшее','Последние 5 дней месяца','месяц'),
('traps',traps,'wait','Ловушки в малых акциях','Заявка сильно ниже вчерашней цены в первый час: резкий провал быстро отыгрывается','Первый час → закрытие','день'),
('weekend',weekend,'wait','Опционы через выходные','За выходные опционы дешевеют сильнее, чем рынок успевает сдвинуться','Пятница → понедельник','выходные'),
('ssr',ssr,'wait','Запрет шорта','Упавшая на 10 % бумага, открывшись выше, днём сползает: коротким продавцам мешает правило биржи','Открытие → закрытие','день'),
('s1a',s1a,'wait','Перед размещением','Малая компания готовится продать новые акции — цена падает две недели','10 дней, шорт','сделка'),
('exdiv',exdiv,'wait','Перед крупной выплатой','Бумагу покупают ради большой выплаты за неделю до отсечки','5 дней','сделка'),
('hot_n',hot_n,'gone','Ночь горячих акций','Самые обсуждаемые бумаги росли ночью','Закрытие → открытие','ночь'),
('gaps',gaps,'gone','Откат разрывов в панику','В дни паники резкие утренние скачки к вечеру возвращаются','Открытие → закрытие','день паники'),
('ibit',ibit,'gone','Вечер биткоин-фонда','После падения днём фонд отрастал с 16:00 до 18:00','16:00 → 18:00','вечер'),
('hot_s',hot_s,'gone','Шорт дня горячих','Горячие бумаги после открытия сползают','Открытие → закрытие','день'),
('prefs',prefs,'gone','Префы в конце месяца','Префы, продавленные перестройкой фондов в последний день месяца, отрастают','10 дней','месяц'),
('news',news,'gone','Ночи перед новостями','Индексы росли ночью перед ФРС, занятостью и инфляцией','Закрытие → открытие','ночь'),
('vix',vix,'gone','Фьючерс на VIX','Ставка на волатильность, когда фьючерс дешевле прогноза','Дни','сделка'),
('flow',flow,'gone','Разворот после дней потоков','После конца месяца и квартальной пятницы крайние бумаги разворачиваются','5 дней','событие'),
('funds',funds,'gone','Возврат фондов','Фонд закрылся у самого низа дня — назавтра отрастает','Закрытие → закрытие','день'),
('bonds',bonds,'gone','Казначейские в конце месяца','Последние четыре дня месяца облигации растут','4 дня','месяц')]
IDS=[r[0] for r in R]; FN={r[0]:r[1] for r in R}
PER={k:'счёта' for k in('rebal','bonds','news','vix','weekend')}      # у этих правил ход считается со $100 всего счёта: размер позиции меняется каждый раз; у прочих — со $100, вложенных в сделку
