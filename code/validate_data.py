"""Sanity-check the app's data files before they go live. Exit code 1 blocks a deploy.
Usage: python3 validate_data.py [app_dir]"""
import json, os, sys, datetime as dt
APP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app')
errs, warn = [], []
def load(f):
    try: return json.load(open(os.path.join(APP, f)))
    except Exception as e: errs.append(f'{f}: cannot read ({e})'); return None
D, MK, P, INS = load('data.json'), load('markets.json'), load('prices.json'), load('insights.json')
for f in ['trades.json', 'events.json', 'fund.json', 'changes.json']: load(f)
if D:
    asof = D.get('asof', '')
    try:
        age = (dt.date.today() - dt.date.fromisoformat(asof)).days
        if age > 4: errs.append(f'data.json as-of {asof} is {age} days old')
    except Exception: errs.append(f'data.json has no valid as-of date ({asof!r})')
    rows = D.get('rows', []); cols = D.get('cols', [])
    if len(rows) < 1500: errs.append(f'only {len(rows)} stocks scored (expected 1,500+)')
    if 'price' in cols:
        i = cols.index('price'); bad = [r[0] for r in rows if not (isinstance(r[i], (int, float)) and 0 < r[i] < 1e6)]
        if len(bad) > len(rows) * .02: errs.append(f'{len(bad)} stocks have missing or impossible prices, e.g. {bad[:5]}')
    for t in ['SPY', 'QQQ', 'AAPL', 'MSFT', 'NVDA']:
        if not any(r[0] == t for r in rows): errs.append(f'{t} missing from data.json')
if MK:
    desks = MK.get('desks', [])
    if len(desks) < 100: errs.append(f'only {len(desks)} market desks (expected 100+)')
    if D and MK.get('asof') and MK.get('asof') != D.get('asof'): warn.append(f"markets.json as-of {MK.get('asof')} differs from data.json {D.get('asof')}")
    sp = next((d for d in desks if d.get('t') == '^GSPC'), None)
    if not sp or not (1000 < (sp.get('s') or {}).get('last', 0) < 50000): errs.append('S&P 500 level missing or out of range')
if P and len(P.get('px', {})) < 1500: errs.append(f"prices.json has only {len(P.get('px', {}))} tickers")
if INS and len(INS.get('pf', {}).get('list', {})) < 20: errs.append('fewer than 20 model portfolios in insights.json')
for w in warn: print('WARN', w)
for e in errs: print('FAIL', e)
print('OK: data passed all checks' if not errs else f'{len(errs)} check(s) failed: keep the previous data live')
sys.exit(1 if errs else 0)
