"""Состояния правила. На входе — вероятности фильтра на конец недели: d = P(сила ≤ 0), h = P(сила ≤ половины), J — точность данных за 24 месяца (сумма 1/дисперсия, в долях опоры).
Пороги записаны заранее; подбор — research/r25_machine.py. Состояние пересматривается раз в неделю, поэтому не мигает внутри недели."""
LOW,OK,WEAK,DEAD,BACK='мало','жив','слабеет','не виден','вернулся'
T=dict(ok_in=.10,ok_out=.25,weak_in=.80,weak_out=.50,dead_in=.50,dead_out=.25,back_in=.05,back_weeks=26,need=6.25)
def step(s,d,h,J,t=T):
    """s — словарь {st: состояние, last: последнее определённое, age: недель в состоянии}; возвращает новый"""
    st,last,age=s['st'],s['last'],s['age']; new=st
    if J<t['need']: new=LOW
    elif d>=t['dead_in']: new=DEAD
    elif st==DEAD: new=BACK if d<=t['back_in'] else (LOW if d<=t['dead_out'] else DEAD)
    elif st==BACK: new=LOW if d>t['ok_out'] else (OK if age>=t['back_weeks'] else BACK)
    elif st==OK: new=WEAK if h>=t['weak_in'] else (LOW if d>t['ok_out'] else OK)
    elif st==WEAK: new=WEAK if h>t['weak_out'] else (OK if d<=t['ok_in'] else LOW)
    else:
        if h>=t['weak_in'] and d<=t['ok_out']: new=WEAK
        elif last==DEAD: new=BACK if d<=t['back_in'] else LOW
        elif d<=t['ok_in']: new=OK
        else: new=LOW
    return dict(st=new,last=new if new!=LOW else last,age=0 if new!=st else age+1)
