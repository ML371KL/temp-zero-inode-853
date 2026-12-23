"""Состояния правила. На входе — вероятности фильтра на конец недели: d = P(сила ≤ 0), h = P(сила ≤ половины), J — точность данных за 24 месяца (сумма 1/дисперсия, в долях опоры).
«Мало данных» — только когда данных действительно мало; данных хватает, а уверенности нет — «под вопросом».
Чтобы слово не мигало: войти в состояние труднее, чем в нём остаться, а «под вопросом» после живого слова ставится, лишь когда сомнение держится третью неделю подряд.
Пороги записаны заранее; подбор — v11/lab/e01–e04 (в 1.0.0 — research/r25_machine.py). Состояние пересматривается раз в неделю, поэтому не мигает внутри недели."""
LOW,OK,WEAK,DEAD,BACK,ASK='мало','жив','слабеет','не виден','вернулся','под вопросом'
SURE=(OK,WEAK,DEAD,BACK)      # определённые слова: их помнит last
T=dict(ok_in=.10,ok_out=.25,weak_in=.80,weak_out=.50,dead_in=.50,dead_out=.25,back_in=.05,back_weeks=26,need=6.25,need_out=5.,ask_weeks=2)
def new(st=LOW,last=LOW,age=0): return dict(st=st,last=last,age=age,wait=0)
def step(s,d,h,J,t=T):
    """s — словарь {st: состояние, last: последнее определённое, age: недель в состоянии, wait: недель сомнения}; возвращает новый"""
    st,last,age,wait=s['st'],s['last'],s['age'],s.get('wait',0); new=st
    if J<(t['need'] if st==LOW else t['need_out']): new=LOW
    elif d>=t['dead_in']: new=DEAD
    elif st==DEAD: new=BACK if d<=t['back_in'] else (ASK if d<=t['dead_out'] else DEAD)
    elif st==BACK: new=ASK if d>t['ok_out'] else (OK if age>=t['back_weeks'] else BACK)
    elif st==OK: new=WEAK if h>=t['weak_in'] else (ASK if d>t['ok_out'] else OK)
    elif st==WEAK: new=WEAK if h>t['weak_out'] else (OK if d<=t['ok_out'] else ASK)
    else:
        if h>=t['weak_in'] and d<=t['ok_out']: new=WEAK
        elif last==DEAD: new=BACK if d<=t['back_in'] else ASK
        elif d<=t['ok_in']: new=OK
        else: new=ASK
    wait=wait+1 if new==ASK and st in(OK,WEAK,BACK) else 0
    if 0<wait<=t['ask_weeks']: new=st
    else: wait=0
    return dict(st=new,last=new if new in SURE else last,age=0 if new!=st else age+1,wait=wait)
