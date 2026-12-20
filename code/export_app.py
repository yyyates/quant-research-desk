"""Export the quant model's data for the research app (quant-model/app/).
Writes app/data.json (market, model, every ticker's metrics) and app/prices.json (weekly closes, 3y).
Run after pipeline.py:  python3 -I export_app.py
Research only, not financial advice. Uses only data already produced by pipeline.py; places no trades."""
import pandas as pd, numpy as np, json, os, re, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipeline as P

BASE = P.BASE; DATA = P.DATA; OUT = f'{BASE}/app'
NAMES = {'SPY':'S&P 500','QQQ':'Nasdaq 100','IWM':'Russell 2000','EFA':'Developed ex-US','EEM':'Emerging markets','VWO':'Emerging (Vanguard)',
 'AFK':'Africa','EZA':'South Africa','INDA':'India','EWZ':'Brazil','EWW':'Mexico','FXI':'China large-cap','MCHI':'China','KWEB':'China internet',
 'EWT':'Taiwan','EWY':'South Korea','EWJ':'Japan','VNM':'Vietnam','EIDO':'Indonesia','TUR':'Turkey','EPOL':'Poland','ARGT':'Argentina',
 'GLD':'Gold','TLT':'20y+ Treasuries','IEF':'7-10y Treasuries','BIL':'T-bills','SHY':'1-3y Treasuries','SGOV':'0-3m T-bills',
 'UPRO':'S&P 500 3x','SSO':'S&P 500 2x','TQQQ':'Nasdaq 100 3x','QLD':'Nasdaq 100 2x','EDC':'Emerging 3x'}


def r4(x, nd=4):
    if x is None: return None
    try:
        x = float(x)
    except Exception:
        return x
    return None if not np.isfinite(x) else round(x, nd)


def load_ff():
    def rd(path, cols):
        rows = []
        for line in open(path):
            m = re.match(r'^\s*(\d{6}),(.*)$', line)
            if m: rows.append([m.group(1)] + [float(v) for v in m.group(2).split(',')])
            elif rows and not line.strip(): break  # monthly block ends; annual block follows
        df = pd.DataFrame(rows, columns=['ym'] + cols).set_index('ym')
        df.index = pd.PeriodIndex([f'{s[:4]}-{s[4:]}' for s in df.index], freq='M')
        return df / 100
    ff = rd(f'{DATA}/F-F_Research_Data_5_Factors_2x3.csv', ['MKT', 'SMB', 'HML', 'RMW', 'CMA', 'RF'])
    mom = rd(f'{DATA}/F-F_Momentum_Factor.csv', ['MOM'])
    return ff.join(mom, how='inner')


def factor_regressions(M, FF, n=60):
    """FF5 + momentum time-series regression of monthly excess returns, last n months (min 24)."""
    fac = ['MKT', 'SMB', 'HML', 'RMW', 'CMA', 'MOM']
    idx = M.index.intersection(FF.index)[-n:]
    X = FF.loc[idx, fac].values; rf = FF.loc[idx, 'RF'].values
    Xc = np.column_stack([np.ones(len(idx)), X])
    out = {}
    for t in M.columns:
        y = M.loc[idx, t].values - rf; ok = np.isfinite(y)
        if ok.sum() < 24: continue
        A = Xc[ok]; yy = y[ok]
        b, *_ = np.linalg.lstsq(A, yy, rcond=None)
        e = yy - A @ b; dof = len(yy) - A.shape[1]
        s2 = e @ e / dof
        try:
            se = np.sqrt(np.diag(s2 * np.linalg.inv(A.T @ A)))
        except np.linalg.LinAlgError:
            continue
        r2 = 1 - (e @ e) / ((yy - yy.mean()) @ (yy - yy.mean()))
        out[t] = dict(a=r4(b[0] * 12), at=r4(b[0] / se[0], 2), b=[r4(v, 3) for v in b[1:]], bt=[r4(v, 1) for v in b[1:] / se[1:]],
                      r2=r4(r2, 3), n=int(len(yy)))
    return out


def risk_ta(px):
    """Risk and technical metrics for one daily close series."""
    r = px.pct_change().dropna()
    if len(r) < 60: return {}
    r1 = r.iloc[-252:]; r3 = r.iloc[-756:]
    q = np.quantile(r1, 0.05)
    dn = r3[r3 < 0]; dd = np.sqrt((np.minimum(r3, 0) ** 2).mean()) * np.sqrt(252)
    e3 = (1 + r3).cumprod(); mdd = (e3 / e3.cummax() - 1).min()
    cagr3 = e3.iloc[-1] ** (252 / len(r3)) - 1
    d = px.diff(); up = d.clip(lower=0).ewm(alpha=1 / 14).mean(); lo = (-d.clip(upper=0)).ewm(alpha=1 / 14).mean()
    rsi = 100 - 100 / (1 + up.iloc[-1] / lo.iloc[-1]) if lo.iloc[-1] > 0 else 100
    w = px.iloc[-252:]
    # Hurst exponent by rescaled range on daily log returns (last ~2y)
    lr = np.log1p(r.iloc[-512:]).values; hs = []
    for k in (8, 16, 32, 64, 128):
        if len(lr) < k * 2: continue
        rs = []
        for i in range(0, len(lr) - k + 1, k):
            s = lr[i:i + k]; z = np.cumsum(s - s.mean()); sd = s.std()
            if sd > 0: rs.append((z.max() - z.min()) / sd)
        if rs: hs.append((np.log(k), np.log(np.mean(rs))))
    hurst = np.polyfit(*zip(*hs), 1)[0] if len(hs) >= 3 else np.nan
    return dict(var95=r4(-q), cvar95=r4(-r1[r1 <= q].mean()), sortino=r4(r3.mean() * 252 / dd if dd > 0 else np.nan, 2),
                calmar=r4(cagr3 / abs(mdd) if mdd < 0 else np.nan, 2), cagr3=r4(cagr3), skew=r4(r1.skew(), 2), kurt=r4(r1.kurt(), 2),
                rsi=r4(rsi, 1), d50=r4(px.iloc[-1] / px.iloc[-50:].mean() - 1) if len(px) >= 50 else None,
                d200=r4(px.iloc[-1] / px.iloc[-200:].mean() - 1) if len(px) >= 200 else None,
                lo52=r4(w.min(), 2), hi52=r4(w.max(), 2), r1m=r4(px.iloc[-1] / px.iloc[-22] - 1) if len(px) > 22 else None,
                r3m=r4(px.iloc[-1] / px.iloc[-64] - 1) if len(px) > 64 else None, ytd=None, hurst=r4(hurst, 2), down_dev=r4(dd))


def parse_scout():
    path = f'{BASE}/../scouting/watchlist.md'
    if not os.path.exists(path): return {}
    txt = open(path).read()
    upd = re.search(r'Updated:\s*([^\n]+)', txt)
    sections, cur = [], None
    for line in txt.splitlines():
        if line.startswith('## '):
            cur = dict(title=line[3:].strip(), rows=[], items=[], head=None); sections.append(cur)
        elif cur is None:
            continue
        elif line.startswith('|') and not re.match(r'^\|[-\s|]+\|$', line):
            cells = [c.strip().replace('**', '') for c in line.strip().strip('|').split('|')]
            if cur['head'] is None: cur['head'] = cells
            else: cur['rows'].append(cells)
        elif line.startswith('- '):
            cur['items'].append(line[2:].replace('**', '').strip())
        elif line.strip() and not line.startswith('|'):
            cur.setdefault('notes', []).append(line.strip().replace('**', ''))
    return dict(updated=upd.group(1).strip() if upd else None, sections=sections)


def main():
    os.makedirs(OUT, exist_ok=True)
    C = pd.read_parquet(f'{DATA}/close.parquet'); V = pd.read_parquet(f'{DATA}/volume.parquet'); E = pd.read_parquet(f'{DATA}/etf.parquet')
    d = E['SPY'].dropna().index[-1]; C = C[C.index <= d]; V = V[V.index <= d]; E = E[E.index <= d]
    SC = pd.read_parquet(f'{DATA}/scorecard.parquet')
    sig = json.load(open(f'{DATA}/signals_latest.json'))
    F = P.features(C, V, d)
    try:
        ml, univ = P.ml_scores(F)
    except Exception as e:
        print('ML scoring skipped:', e); ml, univ = pd.Series(dtype=float), []
    allpx = C.join(E[[c for c in E.columns if c not in C.columns]], how='outer')
    allpx = allpx[allpx.index <= d]

    # --- market regime and breadth
    live = allpx.columns[allpx.iloc[-1].notna()]
    sma200 = allpx[live].rolling(200, min_periods=150).mean()
    above = (allpx[live] > sma200).astype(float).where(sma200.notna())
    breadth = (above.sum(axis=1) / above.notna().sum(axis=1).replace(0, np.nan)).dropna().iloc[-520:]
    bw = breadth.resample('W-FRI').last().dropna()
    spy = E['SPY'].dropna(); sr = spy.pct_change()
    rv = (sr.rolling(21).std() * np.sqrt(252)).dropna()
    spyw = spy.iloc[-520:].resample('W-FRI').last()
    sma_w = spy.rolling(200).mean().iloc[-520:].resample('W-FRI').last()
    qqq = E['QQQ'].dropna()
    dd_spy = float(spy.iloc[-1] / spy.iloc[-252:].max() - 1)

    # --- Fama-French
    FF = load_ff()
    Mret = allpx.resample('ME').last().pct_change(fill_method=None)
    Mret.index = Mret.index.to_period('M')
    regs = factor_regressions(Mret, FF)
    fac = ['MKT', 'SMB', 'HML', 'RMW', 'CMA', 'MOM']
    ff12 = (1 + FF[fac].iloc[-12:]).prod() - 1
    ff60 = (1 + FF[fac].iloc[-60:]).cumprod()

    # --- per-ticker rows
    mlp = ml.rank(pct=True) if len(ml) else pd.Series(dtype=float)
    cols = ['t', 'name', 'price', 'score', 'verdict', 'r1y', 'r3m', 'r1m', 'mom', 'ml', 'momp', 'sharpe', 'mdd', 'vol', 'beta', 'hi52p', 'dvol',
            'above', 'trend', 'lottery', 'univ', 'resmom', 'fip', 'idvol', 'amihud', 'days', 'bh_cagr', 'tr_cagr', 'tr_mdd', 'bh_mdd', 'worst']
    rows, extra = [], {}
    for t, s in SC.iterrows():
        px = allpx[t].dropna() if t in allpx.columns else pd.Series(dtype=float)
        f = F.loc[t] if t in F.index else None
        g = lambda k: (f[k] if f is not None and k in f.index else np.nan)
        rt = risk_ta(px) if len(px) else {}
        rows.append([t, NAMES.get(t), r4(s.price, 2), r4(s.score, 1), s.verdict, r4(s.get('ret_1y')), rt.get('r3m'), rt.get('r1m'), r4(s.get('mom_12_1')),
                     r4(mlp.get(t, np.nan), 3), r4(s.get('mom_pct'), 3), r4(s.get('sharpe_3y'), 2), r4(s.get('maxdd_3y')), r4(s.get('ann_vol')),
                     r4(s.get('beta'), 2), r4(s.get('pct_52w_high'), 3), r4(s.get('dollar_vol_m'), 1),
                     None if pd.isna(s.get('above_200d')) else bool(s.get('above_200d')), r4(s.get('multi_trend'), 2),
                     None if pd.isna(s.get('lottery')) else bool(s.get('lottery')), None if pd.isna(s.get('in_universe')) else bool(s.get('in_universe')),
                     r4(g('resmom'), 2), r4(g('fip'), 3), r4(g('idvol') * np.sqrt(252) if pd.notna(g('idvol')) else np.nan), r4(g('amihud'), 2), int(s.days),
                     r4(s.get('bh_cagr')), r4(s.get('trend_cagr')), r4(s.get('trend_maxdd')), r4(s.get('bh_maxdd')), r4(s.get('worst_day_1y'))])
        x = dict(rt); x.pop('ytd', None)
        if t in regs: x['ff'] = regs[t]
        extra[t] = x

    # --- weekly prices (3y) for charts and the portfolio lab
    W = allpx.iloc[-800:].resample('W-FRI').last().iloc[-157:]
    W = W.loc[:, W.iloc[-1].notna()]
    prices = dict(dates=[str(x.date()) for x in W.index],
                  px={t: [None if not np.isfinite(v) else float(f'{v:.4g}') for v in W[t].values] for t in W.columns})
    # daily closes, last year, for the tickers people look at most
    focus = set(P.WATCH) | set(sig.get('top50', [])) | set(E.columns) | set(SC.index[SC.verdict == 'PASS'])
    D = allpx.iloc[-253:][[t for t in focus if t in allpx.columns]]
    prices['ddates'] = [str(x.date()) for x in D.index]
    prices['dpx'] = {t: [None if not np.isfinite(v) else float(f'{v:.4g}') for v in D[t].values] for t in D.columns if D[t].notna().sum() > 20}

    R = pd.read_pickle(f'{DATA}/research.pkl')
    short = {k: k.split(' (')[0] if k.startswith('v2 Growth') else k for k in R['ST'].index}
    bt = dict(names=[short[k] for k in R['ST'].index],
              stats={c: [r4(v) for v in R['ST'][c].values] for c in ['CAGR', 'Volatility', 'Sharpe', 'Sortino', 'Max drawdown', 'Calmar', 'Beta', 'CAPM alpha',
                                                                       'FF6 alpha (ann.)', 'FF6 alpha t', 'Deflated Sharpe (prob. real)', '% years beat SPY', 'Best year', 'Worst year']},
              oos={c: [r4(v) for v in R['OOS'][c].values] for c in ['CAGR', 'Sharpe', 'Max drawdown']},
              growth=dict(dates=[str(x.date()) for x in R['G'].index], series=[[r4(v, 0) for v in R['G'][k].values] for k in R['ST'].index]),
              years=dict(years=[int(y) if str(y).isdigit() else str(y) for y in R['yrs'].index], series=[[r4(v) for v in R['yrs'][k].values] for k in R['ST'].index]))

    data = dict(asof=str(d.date()), generated=pd.Timestamp.now(tz='UTC').strftime('%Y-%m-%d %H:%M UTC'),
                market=dict(spy=sig['spy'], qqq=sig['qqq'], stock_filter_on=sig['stock_filter_on'],
                            breadth=r4(breadth.iloc[-1], 3), breadth_hist=dict(d=[str(x.date()) for x in bw.index], v=[r4(v, 3) for v in bw.values]),
                            rv21=r4(rv.iloc[-1]), rv_pct=r4((rv.iloc[-2520:] < rv.iloc[-1]).mean(), 3), spy_dd=r4(dd_spy),
                            spy_w=dict(d=[str(x.date()) for x in spyw.index], px=[r4(v, 2) for v in spyw.values], sma=[r4(v, 2) for v in sma_w.values]),
                            spy_1d=r4(sr.iloc[-1]), qqq_1d=r4(qqq.pct_change().iloc[-1]),
                            global_scores=sig['global_scores'], global_picks=sig['global_picks'], names=NAMES),
                model=dict(alloc=sig['alloc'], top50=sig['top50'], top50_w=sig['top50_w'], weights=dict(trend=P.W_TREND, glob=P.W_GLOBAL, stock=P.W_STOCK)),
                factors=dict(names=fac, last=str(FF.index[-1]), ret12=[r4(v) for v in ff12.values],
                             cum=dict(d=[str(p) for p in ff60.index], v=[[r4(v, 3) for v in ff60[c].values] for c in fac]),
                             rf=r4(FF['RF'].iloc[-12:].sum())),
                cols=cols, rows=rows, extra=extra, backtest=bt, scout=parse_scout(), watch=P.WATCH)
    json.dump(data, open(f'{OUT}/data.json', 'w'), separators=(',', ':'), allow_nan=False)
    json.dump(prices, open(f'{OUT}/prices.json', 'w'), separators=(',', ':'), allow_nan=False)
    print('app data', d.date(), len(rows), 'tickers', os.path.getsize(f'{OUT}/data.json') // 1024, 'KB +',
          os.path.getsize(f'{OUT}/prices.json') // 1024, 'KB prices')


if __name__ == '__main__':
    main()
