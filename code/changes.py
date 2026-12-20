"""What changed since the last session: new highs, 200-day crosses, big movers, model verdict changes, new paper trades.
Writes app/changes.json. Run after paper_trades.py:  python3 -I changes.py"""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import markets as MKT
OUT = MKT.OUT
DATA = os.path.join(os.path.dirname(OUT), 'data')

def main():
    d = json.load(open(f'{OUT}/data.json')); cols = d['cols']; ix = {c: i for i, c in enumerate(cols)}
    rows = {r[ix['t']]: r for r in d['rows']}
    liq = {t for t, r in rows.items() if r[ix['name']] is None and (r[ix['dvol']] or 0) >= 10}
    c = pd.read_parquet(f'{DATA}/close.parquet')
    c = c[[t for t in c.columns if t in liq]].iloc[-260:]
    last, prev = c.iloc[-1], c.iloc[-2]
    r1 = (last / prev - 1).replace([np.inf, -np.inf], np.nan).dropna()
    hi = c.iloc[-253:-1].max(); lo = c.iloc[-253:-1].min()
    ma = c.rolling(200).mean(); m_l, m_p = ma.iloc[-1], ma.iloc[-2]
    dv = {t: rows[t][ix['dvol']] for t in liq}
    def pack(ts, n=12): return [[t, round(float(r1.get(t, np.nan)), 4) if t in r1 else None] for t in sorted(ts, key=lambda t: -(dv.get(t) or 0))[:n]]
    newhi = [t for t in r1.index if last[t] > hi[t]]
    newlo = [t for t in r1.index if last[t] < lo[t]]
    up200 = [t for t in r1.index if np.isfinite(m_l[t]) and last[t] > m_l[t] and prev[t] <= m_p[t]]
    dn200 = [t for t in r1.index if np.isfinite(m_l[t]) and last[t] < m_l[t] and prev[t] >= m_p[t]]
    gain = r1.sort_values(ascending=False).head(8); lose = r1.sort_values().head(8)
    # verdict snapshot diff
    sp = f'{DATA}/verdict_snap.json'; snap = json.load(open(sp)) if os.path.exists(sp) else {}
    cur = {t: [r[ix['verdict']], r[ix['score']]] for t, r in rows.items() if r[ix['name']] is None}
    if snap.get('cur', {}).get('date') != d['asof']:
        snap['prev'] = snap.get('cur'); snap['cur'] = {'date': d['asof'], 'v': cur}
        json.dump(snap, open(sp, 'w'), separators=(',', ':'))
    pv = (snap.get('prev') or {}).get('v') or {}
    upg = sorted([t for t, (v, s) in cur.items() if v == 'PASS' and t in pv and pv[t][0] != 'PASS'], key=lambda t: -(dv.get(t) or 0))
    dng = sorted([t for t, (v, s) in cur.items() if t in pv and pv[t][0] == 'PASS' and v != 'PASS'], key=lambda t: -(dv.get(t) or 0))
    tr = json.load(open(f'{OUT}/trades.json'))
    opened = [[x['t'], x.get('name'), x['side'], x.get('trader')] for x in tr['trades'] if x.get('open_date') == tr['asof']]
    closed = [[x['t'], x.get('name'), x['side'], x.get('pnl'), x.get('trader')] for x in tr['trades'] if x.get('close_date') == tr['asof']]
    out = dict(asof=str(c.index[-1].date()), prev_date=str(c.index[-2].date()), n=len(r1), adv=int((r1 > 0).sum()), dec=int((r1 < 0).sum()),
               newhi=pack(newhi), n_newhi=len(newhi), newlo=pack(newlo), n_newlo=len(newlo), up200=pack(up200), n_up200=len(up200), dn200=pack(dn200), n_dn200=len(dn200),
               gain=[[t, round(float(v), 4)] for t, v in gain.items()], lose=[[t, round(float(v), 4)] for t, v in lose.items()],
               verdict_prev=(snap.get('prev') or {}).get('date'), upg=upg[:15], n_upg=len(upg), dng=dng[:15], n_dng=len(dng), opened=opened[:12], closed=closed[:12])
    json.dump(MKT.clean(out), open(f'{OUT}/changes.json', 'w'), separators=(',', ':'))
    print('changes', {k: out[k] for k in ('asof', 'n', 'adv', 'dec', 'n_newhi', 'n_newlo', 'n_up200', 'n_dn200', 'n_upg', 'n_dng')}, len(opened), len(closed))

if __name__ == '__main__':
    main()
