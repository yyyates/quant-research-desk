"""Upcoming earnings calendar for the most-traded stocks and every model-portfolio holding.
Writes app/events.json. Run after insights.py:  python3 -I events.py"""
import json, os, sys, datetime as dt
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import markets as MKT
import yfinance as yf
OUT = MKT.OUT

def tickers():
    d = json.load(open(f'{OUT}/data.json')); cols = d['cols']; ti, dvi, ni = cols.index('t'), cols.index('dvol'), cols.index('name')
    rows = [r for r in d['rows'] if r[ni] is None and r[dvi] is not None]
    top = [r[ti] for r in sorted(rows, key=lambda r: -r[dvi])[:300]]
    ins = json.load(open(f'{OUT}/insights.json')); pf = [h[0] for p in ins['pf']['list'].values() for h in p['holdings']]
    m = json.load(open(f'{OUT}/markets.json')); sh = [h[0] for x in m['desks'] for h in (x.get('holdings') or [])]
    names = {r[ti] for r in rows}
    return sorted({t for t in top + pf + sh if t in names})

def one(t):
    try:
        c = yf.Ticker(t).calendar or {}
        e = c.get('Earnings Date') or []
        if not e: return None
        return dict(t=t, d=str(e[0]), est=bool(c.get('Is Earnings Date Estimate')), eps=c.get('Earnings Average'), epsl=c.get('Earnings Low'), epsh=c.get('Earnings High'), rev=c.get('Revenue Average'))
    except Exception:
        return None

def hist(t):
    try:
        h = yf.Ticker(t).earnings_history
        if h is None or len(h) == 0: return t, None
        out = [[str(q)[:10], float(r.epsActual) if r.epsActual == r.epsActual else None, float(r.epsEstimate) if r.epsEstimate == r.epsEstimate else None, float(r.surprisePercent) if r.surprisePercent == r.surprisePercent else None] for q, r in h.iterrows()]
        return t, out[-8:]
    except Exception:
        return t, None

def main():
    ts = tickers(); today = dt.date.today()
    with ThreadPoolExecutor(8) as ex: res = [r for r in ex.map(one, ts) if r]
    with ThreadPoolExecutor(8) as ex: H = {t: h for t, h in ex.map(hist, ts) if h}
    res = [r for r in res if dt.date.fromisoformat(r['d']) >= today - dt.timedelta(days=1)]
    res.sort(key=lambda r: r['d'])
    json.dump(MKT.clean(dict(asof=str(today), n=len(ts), items=res, hist=H)), open(f'{OUT}/events.json', 'w'), separators=(',', ':'))
    print('events', len(ts), 'scanned', len(res), 'upcoming', 'hist', len(H), res[:2])

if __name__ == '__main__':
    main()
