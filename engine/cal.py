"""Календарь биржи NYSE по правилам: торговые дни вперёд и назад, сокращённые дни, последние дни месяца, третьи пятницы. Разовые закрытия — списком (EXTRA), о новых узнаём из данных: день без цен."""
import datetime as dt
D1=dt.timedelta(1); EXTRA={dt.date(2004,6,11),dt.date(2007,1,2),dt.date(2012,10,29),dt.date(2012,10,30),dt.date(2018,12,5),dt.date(2025,1,9)}
def easter(y):
    a=y%19; b,c=divmod(y,100); d,e=divmod(b,4); g=(b-(b+8)//25+1)//3; h=(19*a+b-d-g+15)%30; i,k=divmod(c,4); l=(32+2*e+2*i-h-k)%7; m=(a+11*h+22*l)//451; q=h+l-7*m+114; return dt.date(y,q//31,q%31+1)
def nth(y,m,wd,n): d=dt.date(y,m,1); return d+dt.timedelta((wd-d.weekday())%7+7*(n-1))
def lastwd(y,m,wd): d=dt.date(y+(m==12),m%12+1,1)-D1; return d-dt.timedelta((d.weekday()-wd)%7)
def obs(d,sat=True): return d-D1 if d.weekday()==5 and sat else d+D1 if d.weekday()==6 else d
_H={}
def holidays(y):
    if y not in _H:
        h={obs(dt.date(y,7,4)),obs(dt.date(y,12,25)),nth(y,1,0,3),nth(y,2,0,3),easter(y)-dt.timedelta(2),lastwd(y,5,0),nth(y,9,0,1),nth(y,11,3,4)}; n=dt.date(y,1,1)
        if n.weekday()!=5: h.add(obs(n))              # 1 января в субботу биржа не переносит на пятницу
        if y>=2022: h.add(obs(dt.date(y,6,19)))
        _H[y]=h
    return _H[y]
def is_open(d): return d.weekday()<5 and d not in holidays(d.year) and d not in EXTRA
def half(d):
    """сокращённый день: закрытие в 13:00"""
    t=nth(d.year,11,3,4); return is_open(d) and (d==t+D1 or (d.month==12 and d.day==24) or (d.month==7 and d.day==3 and d.weekday()<4))
def shift(d,n):
    """торговый день через n торговых дней (n<0 — назад); для выходного счёт идёт от ближайшего прошлого"""
    s=D1 if n>0 else -D1
    while n: 
        d+=s
        if is_open(d): n+=-1 if n>0 else 1
    return d
def nxt(d): return shift(d,1)
def last_of_month(y,m):
    d=dt.date(y+(m==12),m%12+1,1)-D1
    while not is_open(d): d-=D1
    return d
def third_friday(y,m): return nth(y,m,4,3)
def days(a,b):
    o=[]
    while a<=b:
        if is_open(a): o.append(a)
        a+=D1
    return o
