"""Quant model v2 daily pipeline: refresh prices, compute signals, score tickers, track paper portfolio, rebuild Excel.
Run: python3 -I pipeline.py [--full-download]"""
import pandas as pd, numpy as np, warnings, sys, os, json, datetime as dt
warnings.filterwarnings('ignore')
BASE='/mnt/project-files/quant-model'; DATA=f'{BASE}/data'; XLSX=f'{BASE}/quant_portfolio_tracker_v2.xlsx'
ETFS=['SPY','QQQ','IWM','EFA','EEM','VWO','AFK','EZA','INDA','EWZ','EWW','FXI','MCHI','KWEB','EWT','EWY','EWJ','VNM','EIDO','TUR','EPOL','ARGT','GLD','TLT','IEF','BIL','SHY','UPRO','SSO','TQQQ','QLD','EDC','SGOV']
GLOBAL=['SPY','QQQ','IWM','EFA','EEM','EWZ','EWW','EWY','EWT','EWJ','EZA','FXI','AFK','INDA','VNM','EIDO','TUR','EPOL','ARGT','GLD','TLT']
WATCH=['FRVO','AXM','ANT','LYCA','WWB','CBRS','ORKA','JMIA','AFK','EZA','SPCX','AVAV','PRM','SMDS','AVGO','NVDA','PLTR']
START_DATE=pd.Timestamp('2026-12-14'); START_CASH=500.0; MONTHLY=150.0
W_TREND, W_GLOBAL, W_STOCK = 0.60, 0.20, 0.20
NSTOCK_BT=50; NSTOCK_BUY=10

def download(tickers, start):
    import yfinance as yf
    out_c, out_v = [], []
    for i in range(0, len(tickers), 150):
        ch = tickers[i:i+150]
        for _ in range(3):
            try:
                d = yf.download(ch, start=start, progress=False, auto_adjust=True, threads=True); break
            except Exception as e: print('retry', e)
        if isinstance(d.columns, pd.MultiIndex):
            out_c.append(d['Close']); out_v.append(d['Volume'])
    return pd.concat(out_c, axis=1), pd.concat(out_v, axis=1)

def update_data(full=False):
    C = pd.read_parquet(f'{DATA}/close.parquet'); V = pd.read_parquet(f'{DATA}/volume.parquet'); E = pd.read_parquet(f'{DATA}/etf.parquet')
    q = load_inputs().get('queue', [])
    extra = [t for t in WATCH + q if t not in C.columns and t not in E.columns]
    start = '2000-01-01' if full else (C.index[-1] - pd.Timedelta(days=10)).strftime('%Y-%m-%d')
    nc, nv = download(sorted(set(C.columns)), start)
    ne, _ = download(ETFS, (E.index[-1] - pd.Timedelta(days=10)).strftime('%Y-%m-%d'))
    if extra:
        xc, xv = download(sorted(set(extra)), '2000-01-01'); xc = xc.dropna(axis=1, how='all')
        C = C.join(xc, how='outer') if len(xc.columns) else C; V = V.join(xv[xc.columns], how='outer') if len(xc.columns) else V
    def merge(old, new):
        new = new.dropna(how='all')
        if new.empty: return old
        comb = old.combine_first(new); comb.loc[new.index, new.columns] = new.where(new.notna(), comb.loc[new.index, new.columns])
        return comb.sort_index()
    C = merge(C, nc); V = merge(V, nv.reindex(columns=nc.columns)); E = merge(E, ne)
    # drop a partial (intraday) bar: keep only dates where SPY has a value
    last = E['SPY'].dropna().index[-1]; C = C[C.index <= last]; V = V[V.index <= last]; E = E[E.index <= last]
    C.astype('float32').to_parquet(f'{DATA}/close.parquet'); V.astype('float32').to_parquet(f'{DATA}/volume.parquet'); E.to_parquet(f'{DATA}/etf.parquet')
    return C, V, E

def load_inputs():
    """Read the person's own entries (account log, test queue) from the existing workbook so a rebuild keeps them."""
    out = {'log': {}, 'queue': []}
    if not os.path.exists(XLSX): return out
    from openpyxl import load_workbook
    try:
        wb = load_workbook(XLSX, data_only=False)
    except Exception as e:
        print('could not read existing workbook, starting fresh:', e); return out
    if 'My Account' in wb.sheetnames:
        ws = wb['My Account']
        for r in range(6, ws.max_row + 1):
            d, val, dep = ws.cell(r, 1).value, ws.cell(r, 3).value, ws.cell(r, 2).value
            if isinstance(d, dt.datetime) and isinstance(val, (int, float)): out['log'][d.date().isoformat()] = (val, dep)
    if 'Dashboard' in wb.sheetnames and isinstance(wb['Dashboard']['C11'].value,(int,float)): out['acct']=wb['Dashboard']['C11'].value
    if 'Ticker Lab' in wb.sheetnames:
        for c in range(2, 7):
            v = wb['Ticker Lab'].cell(6, c).value
            if isinstance(v, str) and v.strip(): out['queue'].append(v.strip().upper()); out.setdefault('lab', []).append(v.strip().upper())
    # test queue: Ticker Lab column A (current layout) or the old Stock Tester tab (layout before Dec 17 2026)
    from build_xlsx import QUEUE_FIRST_ROW, QUEUE_LEN
    for name, rows in (('Ticker Lab', range(QUEUE_FIRST_ROW, QUEUE_FIRST_ROW + QUEUE_LEN)), ('Stock Tester', range(22, 42))):
        if name not in wb.sheetnames: continue
        for r in rows:
            v = wb[name].cell(r, 1).value
            if isinstance(v, str) and v.strip(): out['queue'].append(v.strip().upper()); out.setdefault('tester', []).append(v.strip().upper())
    return out

def features(C, V, d):
    """Features for every ticker on day d using data up to d (inclusive)."""
    C = C[C.index <= d].iloc[-600:]; V = V.reindex(C.index)
    R = C.pct_change(fill_method=None).clip(-0.9, 3); DV = C * V; lr = np.log1p(R); cum = lr.cumsum()
    mkt = R.where(DV.rolling(63, min_periods=40).median().notna()).mean(axis=1)
    L = lambda s: s.iloc[-1]
    f = {}
    f['r1'] = L(cum - cum.shift(21)); f['r3'] = L(cum.shift(21) - cum.shift(63)); f['r6'] = L(cum.shift(21) - cum.shift(126))
    f['mom'] = L(cum.shift(21) - cum.shift(252)); f['hi52'] = L(C / C.rolling(252, min_periods=200).max())
    f['vol'] = L(R.rolling(63, min_periods=50).std())
    beta = R.rolling(252, min_periods=200).cov(mkt).div(mkt.rolling(252, min_periods=200).var(), axis=0); f['beta'] = L(beta)
    res = R.sub(beta.mul(mkt, axis=0)); f['idvol'] = L(res.rolling(63, min_periods=50).std())
    rc = np.log1p(res.clip(-.9, 3)).cumsum(); f['resmom'] = L((rc.shift(21) - rc.shift(252)) / res.rolling(252, min_periods=200).std())
    f['maxret'] = L(R.rolling(21, min_periods=15).max()); f['skew'] = L(R.rolling(63, min_periods=50).skew())
    pos = (R > 0).astype(float).where(R.notna()); neg = (R < 0).astype(float).where(R.notna())
    pp = pos.rolling(231, min_periods=180).mean().shift(21); pn = neg.rolling(231, min_periods=180).mean().shift(21)
    f['fip'] = L(-(np.sign(cum.shift(21) - cum.shift(252)) * (pn - pp)))
    f['dist200'] = L(C / C.rolling(200, min_periods=150).mean() - 1)
    f['ldv'] = L(np.log(DV.rolling(63, min_periods=40).median()))
    f['amihud'] = L(np.log((R.abs() / DV.replace(0, np.nan)).rolling(21, min_periods=15).mean() * 1e9))
    F = pd.DataFrame(f); F['price'] = L(C); F['dvol'] = L(DV.rolling(63, min_periods=40).median())
    return F

FEATS = ['r1','r3','r6','mom','hi52','vol','beta','idvol','resmom','maxret','skew','fip','dist200','ldv','amihud']

def ml_scores(F):
    import lightgbm as lgb
    m = lgb.Booster(model_file=f'{DATA}/lgb_latest.txt')
    elig = F[(F.price > 5) & (F.vol > 0.006) & F[FEATS].notna().all(axis=1)]
    univ = elig.dvol.nlargest(1000).index
    X = elig[FEATS].rank(pct=True) - 0.5
    s = pd.Series(m.predict(X[FEATS]), X.index)
    return s, univ

def trend_state(px, tv=0.45, L=3.0):
    r = px.pct_change(); sma = px.rolling(200).mean(); ew = np.sqrt((r**2).ewm(halflife=20).mean() * 252)
    on = bool(px.iloc[-1] > sma.iloc[-1]); lev = float(min(L, tv / ew.iloc[-1])) if on else 0.0
    return dict(price=float(px.iloc[-1]), sma200=float(sma.iloc[-1]), on=on, vol=float(ew.iloc[-1]), exposure=lev, gap=float(sma.iloc[-1] / px.iloc[-1] - 1))

def global_picks(E, rf12=0.04, K=5):
    Em = E[GLOBAL].resample('ME').last(); Em = pd.concat([Em.iloc[:-1], E[GLOBAL].iloc[[-1]]])
    ok = Em.columns[Em.iloc[-13:].notna().all()]
    sc = sum(Em[ok].iloc[-1] / Em[ok].iloc[-1 - k] - 1 for k in (3, 6, 12)) / 3
    sc = sc.sort_values(ascending=False)
    return sc, list(sc[sc > rf12].index[:K])

def scorecard(C, V, E, F, ml, univ):
    allpx = C.join(E[[c for c in E.columns if c not in C.columns]], how='outer')
    rows = []
    mlp = ml.rank(pct=True)
    momp = F['mom'].rank(pct=True)
    for t in allpx.columns:
        px = allpx[t].dropna()
        if len(px) < 5: continue
        r = px.pct_change().dropna(); n = len(px)
        row = dict(ticker=t, days=n, price=float(px.iloc[-1]))
        if n < 260:
            row.update(verdict='TOO NEW - watch', score=np.nan); rows.append(row); continue
        p3 = px.iloc[-756:]; r3 = p3.pct_change().dropna(); e3 = (1 + r3).cumprod()
        sma = px.rolling(200).mean(); on = (px > sma).shift(1).fillna(False)
        bh = (1 + r).prod() ** (252 / len(r)) - 1; tr = (1 + r.where(on.loc[r.index], 0.0001)).prod() ** (252 / len(r)) - 1
        eb = (1 + r).cumprod(); et = (1 + r.where(on.loc[r.index], 0.0001)).cumprod()
        row.update(ret_1y=float(px.iloc[-1] / px.iloc[-253] - 1), above_200d=bool(px.iloc[-1] > sma.iloc[-1]),
                   multi_trend=float(np.mean([px.iloc[-1] > px.rolling(n_).mean().iloc[-1] for n_ in (50, 100, 200)])),
                   ann_vol=float(r.iloc[-63:].std() * np.sqrt(252)), sharpe_3y=float(r3.mean() / r3.std() * np.sqrt(252)),
                   maxdd_3y=float((e3 / e3.cummax() - 1).min()), worst_day_1y=float(r.iloc[-252:].min()),
                   bh_cagr=float(bh), trend_cagr=float(tr), bh_maxdd=float((eb / eb.cummax() - 1).min()), trend_maxdd=float((et / et.cummax() - 1).min()))
        if t in F.index:
            row.update(mom_12_1=float(np.expm1(F.at[t, 'mom'])) if pd.notna(F.at[t, 'mom']) else np.nan,
                       pct_52w_high=float(F.at[t, 'hi52']) if pd.notna(F.at[t, 'hi52']) else np.nan,
                       beta=float(F.at[t, 'beta']) if pd.notna(F.at[t, 'beta']) else np.nan,
                       dollar_vol_m=float(F.at[t, 'dvol'] / 1e6) if pd.notna(F.at[t, 'dvol']) else np.nan,
                       ml_pct=float(mlp.get(t, np.nan)), mom_pct=float(momp.get(t, np.nan)), lottery=bool(F.at[t, 'maxret'] > 0.10) if pd.notna(F.at[t, 'maxret']) else False,
                       in_universe=t in univ)
        # composite score 0-100
        parts = []
        if pd.notna(row.get('ml_pct', np.nan)): parts.append(40 * row['ml_pct'])
        else: parts.append(20)
        parts.append(20 * row['multi_trend'])
        parts.append(15 * min(max(row['sharpe_3y'], 0), 1.5) / 1.5)
        parts.append(15 * (1 - min(abs(row['maxdd_3y']), 0.8) / 0.8))
        parts.append(10 * (1 if row.get('dollar_vol_m', 100) >= 5 else 0))
        sc = sum(parts) - (5 if row.get('lottery') else 0)
        row['score'] = round(sc, 1)
        liquid = row.get('dollar_vol_m', 100) >= 5
        row['verdict'] = 'PASS' if (sc >= 65 and row['above_200d'] and liquid) else ('WATCH' if sc >= 50 else 'FAIL')
        rows.append(row)
    return pd.DataFrame(rows).set_index('ticker')

def paper_portfolio(E, hist):
    """Daily paper portfolio following v2 Growth with real ETF prices since START_DATE. hist: dict date->target weights (saved daily)."""
    path = f'{DATA}/paper.json'
    st = json.load(open(path)) if os.path.exists(path) else {'rows': []}
    return st

def run(full=False, skip_download=False):
    if skip_download:
        C = pd.read_parquet(f'{DATA}/close.parquet'); V = pd.read_parquet(f'{DATA}/volume.parquet'); E = pd.read_parquet(f'{DATA}/etf.parquet')
    else:
        C, V, E = update_data(full)
    d = E['SPY'].dropna().index[-1]
    E = E[E.index <= d]; C = C[C.index <= d]; V = V[V.index <= d]
    F = features(C, V, d); ml, univ = ml_scores(F)
    q = trend_state(E['QQQ'].dropna()); s = trend_state(E['SPY'].dropna())
    gsc, gpicks = global_picks(E)
    stock_on = s['on']
    top = ml[ml.index.isin(univ)].nlargest(NSTOCK_BT)
    iv = 1 / F.loc[top.index, 'vol']; sw = iv / iv.sum()
    SC = scorecard(C, V, E, F, ml, univ)
    # target allocation (fractions of account)
    alloc = {}
    tq = W_TREND * q['exposure'] / 3.0
    if tq > 0: alloc['TQQQ'] = tq
    if gpicks:
        for g in gpicks: alloc[g] = alloc.get(g, 0) + W_GLOBAL / 5
    buy = top.index[:NSTOCK_BUY]; bw = sw[buy] / sw[buy].sum()
    if stock_on:
        for t in buy: alloc[t] = alloc.get(t, 0) + W_STOCK * bw[t]
    alloc['SGOV'] = 1 - sum(alloc.values())
    sig = dict(date=str(d.date()), qqq=q, spy=s, stock_filter_on=stock_on, global_scores=gsc.round(4).to_dict(), global_picks=gpicks,
               alloc=alloc, top50=list(top.index), top50_w=sw.round(4).to_dict())
    hist_path = f'{DATA}/signal_history.json'
    H = json.load(open(hist_path)) if os.path.exists(hist_path) else {}
    H[sig['date']] = dict(alloc=alloc, qqq_exposure=q['exposure'], spy_on=s['on'], qqq_on=q['on'])
    json.dump(H, open(hist_path, 'w'), indent=1, default=float)
    json.dump(sig, open(f'{DATA}/signals_latest.json', 'w'), indent=1, default=float)
    SC.to_parquet(f'{DATA}/scorecard.parquet')
    import build_xlsx; build_xlsx.build(sig, SC, F, ml, univ, E, H, load_inputs())
    print('done', d.date(), alloc)

if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    run(full='--full-download' in sys.argv, skip_download='--skip-download' in sys.argv)
