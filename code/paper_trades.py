"""Simulated (paper) trade ideas for the research site's fictional trader desks.
Each run: marks open paper trades to the latest close, closes them at stop, target or after 63 trading days,
and opens new ideas where a desk's trend call is strong AND the same setup has paid on that asset since 2010 (avg > 0.1R over 10+ trades). Each idea carries a backtest of the same setup on that asset.
No real orders are ever placed. Writes data/trade_log.json and app/trades.json.
Run after markets.py:  python3 -I paper_trades.py"""
import pandas as pd, numpy as np, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import markets as MKT
BASE = MKT.BASE; DATA = MKT.DATA; OUT = MKT.OUT; LOG = f'{DATA}/trade_log.json'
BOOK = 100_000; RISK = 0.01; HOLD = 63; STOP_K = 2.5; RR = 2.0; MAXW = 0.25


def signal_series(s, spy=None):
    """Weekly trend call score in [-1, 1]: trend-following score, 200-day trend and 3-month relative strength."""
    d = s.dropna()
    ts = sum(np.sign(d / d.shift(k) - 1) for k in (21, 63, 126, 252)) / 4
    above = np.sign(d - d.rolling(200).mean())
    rel = d / d.shift(63) - 1
    if spy is not None:
        b = spy.reindex(d.index).ffill(); rel = (d / d.shift(63)) / (b / b.shift(63)) - 1
    return (0.5 * ts + 0.3 * above + 0.2 * np.sign(rel)).dropna()


def simulate(s, i, side, vol):
    """Walk forward from index i: exit at stop, target or after HOLD days. Returns (R multiple, return, days)."""
    p0 = s.iloc[i]; dist = p0 * vol * np.sqrt(5 / 252) * STOP_K
    stop = p0 - side * dist; tgt = p0 + side * dist * RR
    seg = s.iloc[i + 1:i + 1 + HOLD]
    for k, p in enumerate(seg.values):
        if side * (p - stop) <= 0: return (side * (p - p0) / dist, side * (p / p0 - 1), k + 1)
        if side * (p - tgt) >= 0: return (side * (p - p0) / dist, side * (p / p0 - 1), k + 1)
    if len(seg) < HOLD: return None
    p = seg.iloc[-1]; return (side * (p - p0) / dist, side * (p / p0 - 1), HOLD)


def backtest(s, spy):
    """Every Friday since 2010 where the call was as strong as an idea needs, take the trade; summarise results."""
    s = s.dropna(); sig = signal_series(s, spy); vol = s.pct_change().rolling(63).std() * np.sqrt(252)
    res = {1: [], -1: []}
    fr = sig[sig.index.dayofweek == 4]
    fr = fr[fr.index >= pd.Timestamp('2010-01-01')]
    pos = {d: n for n, d in enumerate(s.index)}
    last_exit = {1: -1, -1: -1}
    for d, v in fr.items():
        side = 1 if v >= 0.6 else -1 if v <= -0.6 else 0
        if not side or d not in pos or not np.isfinite(vol.get(d, np.nan)): continue
        i = pos[d]
        if i <= last_exit[side]: continue  # one trade at a time per side
        r = simulate(s, i, side, vol[d])
        if r: res[side].append(r); last_exit[side] = i + r[2]
    out = {}
    for side, rs in res.items():
        if len(rs) < 5: continue
        R = np.array([x[0] for x in rs]); ret = np.array([x[1] for x in rs])
        out['long' if side == 1 else 'short'] = dict(n=len(rs), win=round(float((R > 0).mean()), 3), avgR=round(float(R.mean()), 2),
                                                    avg_ret=round(float(ret.mean()), 4), days=round(float(np.mean([x[2] for x in rs])), 0))
    return out


def main():
    m = json.load(open(f'{OUT}/markets.json'))
    px = pd.read_parquet(MKT.CACHE); spy = px['SPY'].dropna()
    C = pd.read_parquet(f'{DATA}/close.parquet')
    today = m['asof']
    log = json.load(open(LOG)) if os.path.exists(LOG) else {'started': today, 'trades': []}
    tradable = [d for d in m['desks'] if not d.get('rate') and d['group'] != 'Volatility']
    meta = {d['t']: dict(name=d['name'], group=d['group'], sub=d.get('sub')) for d in tradable}
    for r in m['radar']['rows'][:12]:
        meta.setdefault(r['t'], dict(name=r['t'], group='Stocks', sub=None))
    def series(t):
        if t in px.columns and px[t].notna().sum() > 300: return px[t].dropna()
        if t in C.columns: return C[t].dropna().astype(float)
        return None
    # 1) mark and close open trades
    for tr in log['trades']:
        if tr['status'] != 'open': continue
        s = series(tr['t'])
        if s is None: continue
        after = s[s.index > pd.Timestamp(tr['open_date'])]
        tr['last'] = round(float(s.iloc[-1]), 4); tr['last_date'] = str(s.index[-1].date())
        dist = abs(tr['entry'] - tr['stop'])
        for k, (d, p) in enumerate(after.items()):
            hit = 'stop' if tr['side'] * (p - tr['stop']) <= 0 else 'target' if tr['side'] * (p - tr['target']) >= 0 else ('time' if k + 1 >= HOLD else None)
            if hit:
                tr.update(status='closed', exit=round(float(p), 4), close_date=str(d.date()), reason=hit); break
        px_now = tr.get('exit', tr['last'])
        tr['r'] = round(tr['side'] * (px_now - tr['entry']) / dist, 2) if dist else 0
        tr['pnl'] = round(tr['side'] * (px_now - tr['entry']) * tr['units'], 2)
        tr['ret'] = round(tr['side'] * (px_now / tr['entry'] - 1), 4)
    # 2) open new ideas where the call is strong and nothing is open on that ticker
    open_t = {t['t'] for t in log['trades'] if t['status'] == 'open'}
    ideas = {}
    for t, mt in meta.items():
        s = series(t)
        if s is None or len(s) < 400: continue
        sig = signal_series(s, spy if mt['group'] != 'Stocks' else spy)
        v = float(sig.iloc[-1]); side = 1 if v >= 0.6 else -1 if v <= -0.6 else 0
        if mt['group'] == 'Stocks' and side != 1: continue  # the growth desk only buys
        vol = float(s.pct_change().iloc[-63:].std() * np.sqrt(252))
        p0 = float(s.iloc[-1]); dist = p0 * vol * np.sqrt(5 / 252) * STOP_K
        units = min(BOOK * RISK / dist, BOOK * MAXW / p0) if dist > 0 else 0
        bt = backtest(s, spy)
        idea = dict(t=t, **mt, score=round(v, 2), side=side, entry=round(p0, 4), stop=round(p0 - side * dist, 4) if side else None,
                    target=round(p0 + side * dist * RR, 4) if side else None, units=round(units, 4), notional=round(units * p0, 0),
                    risk=round(units * dist, 0), vol=round(vol, 4), bt=bt, date=today)
        b = bt.get('long' if side == 1 else 'short') if side else None
        idea['edge'] = bool(b and b['n'] >= 10 and b['avgR'] > 0.1)
        ideas[t] = idea
        if side and idea['edge'] and t not in open_t:
            log['trades'].append(dict(id=f'{today}-{t}', t=t, **mt, side=side, open_date=today, entry=idea['entry'], stop=idea['stop'], target=idea['target'],
                                      units=idea['units'], status='open', last=idea['entry'], last_date=today, r=0.0, pnl=0.0, ret=0.0))
    json.dump(log, open(LOG, 'w'), indent=0)
    json.dump(MKT.clean(dict(asof=today, book=BOOK, risk=RISK, hold=HOLD, stop_k=STOP_K, rr=RR, started=log['started'], ideas=ideas, trades=log['trades'])),
              open(f'{OUT}/trades.json', 'w'), separators=(',', ':'))
    print('paper trades', today, len(ideas), 'ideas;', sum(t['status'] == 'open' for t in log['trades']), 'open;', sum(t['status'] == 'closed' for t in log['trades']), 'closed')


if __name__ == '__main__':
    main()
