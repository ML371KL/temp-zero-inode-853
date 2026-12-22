"""Yahoo без ключа: котировки пачками (v7, до 400 бумаг в запросе), дневные и часовые ряды по одной бумаге (v8).
Только стандартная библиотека. Все сбои — исключением YahooError: тихого «пустого успеха» нет (ноль котировок при коде 200 — тоже сбой)."""
import urllib.request,urllib.parse,urllib.error,http.cookiejar,json,time,datetime as dt
UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'
FIELDS=('symbol','quoteType','exchange','marketState','regularMarketTime','regularMarketOpen','regularMarketDayHigh','regularMarketDayLow','regularMarketPrice','regularMarketVolume','regularMarketPreviousClose','bid','ask','preMarketPrice','preMarketTime','postMarketPrice','earningsTimestamp','earningsTimestampStart','earningsTimestampEnd','isEarningsDateEstimate','sharesOutstanding')
class YahooError(RuntimeError): pass
def symbol(t):
    """тикер SEC/Sharadar → Yahoo: BRK.B → BRK-B"""
    return t.replace('.','-').replace('/','-')
class Yahoo:
    def __init__(self,pause=.35,timeout=25,opener=None):
        self.op=opener or urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())); self.crumb=None; self.pause=pause; self.timeout=timeout; self.n=0; self.last=0.
    def _get(self,u,tries=3):
        e_=None
        for a in range(tries):
            w=self.last+self.pause-time.time()
            if w>0: time.sleep(w)
            self.last=time.time(); self.n+=1
            try: return self.op.open(urllib.request.Request(u,headers={'User-Agent':UA,'Accept':'*/*'}),timeout=self.timeout).read()
            except urllib.error.HTTPError as e:
                e_=e
                if e.code in(400,404,422): raise YahooError(f'{e.code} {u[:90]}') from e
                if e.code==401: self.crumb=None; raise YahooError('401') from e
                time.sleep((20 if e.code==429 else 2)*(a+1))       # 429 — пауза, а не напор
            except OSError as e: e_=e; time.sleep(1.5*(a+1))
        raise YahooError(f'{e_!r}'[:160])
    def _crumb(self):
        if self.crumb is None:
            try: self.op.open(urllib.request.Request('https://fc.yahoo.com/',headers={'User-Agent':UA}),timeout=self.timeout).read()
            except urllib.error.HTTPError: pass                     # отвечает 404, но куку ставит
            c=self._get('https://query2.finance.yahoo.com/v1/test/getcrumb').decode().strip()
            if not c or len(c)>64 or '<' in c: raise YahooError('пропуск (crumb) не выдан')
            self.crumb=c
        return self.crumb
    def quotes(self,syms,batch=400,min_share=.5):
        """список словарей по бумагам; порядок не гарантирован. Меньше половины ответов в пачке — сбой"""
        out=[]
        for i in range(0,len(syms),batch):
            s=syms[i:i+batch]
            for a in(0,1):
                u='https://query1.finance.yahoo.com/v7/finance/quote?symbols='+urllib.parse.quote(','.join(s))+'&crumb='+urllib.parse.quote(self._crumb())
                try: r=json.loads(self._get(u)).get('quoteResponse',{}).get('result') or []; break
                except YahooError as e:
                    if str(e)!='401' or a: raise
            if len(r)<min_share*len(s) and len(s)>20: raise YahooError(f'куцый ответ: {len(r)} из {len(s)}')
            out+=r
        return out
    def chart(self,sym,interval='1d',rng=None,p1=None,p2=None,prepost=False):
        """ряд одной бумаги: (мета, список баров [время UTC, o,h,l,c,v,adjclose], дивиденды {дата: сумма}, сплиты {дата: число})"""
        q=(f'range={rng}' if rng else f'period1={int(p1)}&period2={int(p2)}')+f'&interval={interval}&events=div%2Csplit'+('&includePrePost=true' if prepost else '')
        j=json.loads(self._get(f'https://query{1+self.n%2}.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?{q}'))['chart']['result'][0]; t=j.get('timestamp') or []; k=j['indicators']['quote'][0]; ac=(j['indicators'].get('adjclose') or [{}])[0].get('adjclose') or k.get('close') or []
        ev=j.get('events') or {}; day=lambda x:(dt.datetime.fromtimestamp(x,dt.timezone.utc)-dt.timedelta(hours=4.5)).date()
        return j['meta'],[(x,k['open'][i],k['high'][i],k['low'][i],k['close'][i],k['volume'][i],ac[i]) for i,x in enumerate(t) if k['close'][i] is not None],{day(v['date']):v['amount'] for v in (ev.get('dividends') or {}).values()},{day(v['date']):v['numerator']/v['denominator'] for v in (ev.get('splits') or {}).values()}
