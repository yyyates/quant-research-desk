"""Cross-asset links, seasonality, crisis behaviour and scenario betas for every stock; market forecasts by desk;
and walk-forward model portfolios for the research site's trader characters.
Writes app/insights.json. Run after markets.py:  python3 -I insights.py
Research only. Backtests use today's listed stocks (survivorship bias) and ignore taxes; real results would be lower."""
import pandas as pd, numpy as np, json, os, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import markets as MKT
from paper_trades import signal_series
DATA = MKT.DATA; OUT = MKT.OUT; r4 = MKT.r4
DRIVERS = [('SPY', 'S&P 500', 'pct'), ('^TNX', '10-year yield', 'diff'), ('DX-Y.NYB', 'US dollar', 'pct'), ('CL=F', 'Oil', 'pct'), ('GC=F', 'Gold', 'pct'), ('HG=F', 'Copper', 'pct'), ('BTC-USD', 'Bitcoin', 'pct')]
EPISODES = [('2008 financial crisis', '2007-10-09', '2009-03-09'), ('2011 US downgrade', '2011-07-22', '2011-10-03'), ('2015-16 China scare', '2015-08-10', '2016-02-11'),
            ('2018 Q4 sell-off', '2018-09-20', '2018-12-24'), ('2020 Covid crash', '2020-02-19', '2020-03-23'), ('2020 rebound', '2020-03-23', '2020-08-31'),
            ('2022 rate shock', '2022-01-03', '2022-10-12'), ('2023 bank scare', '2023-03-08', '2023-03-17')]


def stock_links(C, px):
    W = C.iloc[-800:].resample('W-FRI').last(); W = W.loc[:, W.iloc[-1].notna()]
    R = W.pct_change(fill_method=None).iloc[-156:]
    Dw = px[[d for d, _, _ in DRIVERS]].resample('W-FRI').last().reindex(R.index.union(px.index).intersection(px.resample('W-FRI').last().index))
    Dw = px[[d for d, _, _ in DRIVERS]].resample('W-FRI').last()
    X = pd.DataFrame({d: (Dw[d].diff() if k == 'diff' else Dw[d].pct_change()) for d, _, k in DRIVERS}).reindex(R.index)
    out = {}
    for t in R.columns:
        j = pd.concat([R[t], X], axis=1).dropna()
        if len(j) < 60: continue
        y = j.iloc[:, 0].values; A = np.column_stack([np.ones(len(j)), j.iloc[:, 1:].values])
        b, *_ = np.linalg.lstsq(A, y, rcond=None)
        c1 = j.iloc[-52:].corr().iloc[0, 1:].values
        out[t] = dict(c=[r4(v, 2) for v in c1], b=[r4(v, 3) for v in b[1:]], r2=r4(1 - np.var(y - A @ b) / np.var(y), 2))
    return out


def seasonality_all(C):
    M = C.iloc[-2700:].resample('ME').last().pct_change(fill_method=None).iloc[-121:-1]
    g = M.groupby(M.index.month)
    avg = g.mean(); hit = g.apply(lambda x: (x > 0).sum() / x.notna().sum())
    n = M.notna().sum()
    return {t: [[r4(avg.at[m, t], 3) for m in range(1, 13)], [r4(hit.at[m, t], 2) for m in range(1, 13)]] for t in C.columns if n.get(t, 0) >= 60}


def episodes(C, E):
    allpx = C.join(E[[c for c in E.columns if c not in C.columns]], how='outer')
    out = {}
    for name, a, b in EPISODES:
        A = allpx[allpx.index <= a].iloc[-1]; B = allpx[allpx.index <= b].iloc[-1]
        out[name] = (B / A - 1)
    df = pd.DataFrame(out)
    return {t: [r4(v, 3) for v in row] for t, row in df.iterrows() if row.notna().any()}


def forecasts(m, px):
    spy = px['SPY'].dropna(); out = {}
    for d in m['desks']:
        if d.get('rate') or d['t'] not in px.columns: continue
        s = px[d['t']].dropna()
        if len(s) < 1500: continue
        sig = signal_series(s, spy); fwd = s.shift(-21) / s - 1
        j = pd.concat([sig, fwd], axis=1, keys=['sig', 'fwd']).dropna().iloc[::5]
        if len(j) < 150: continue
        bins = [-1.01, -0.6, -0.2, 0.2, 0.6, 1.01]
        j['b'] = pd.cut(j.sig, bins, labels=False)
        cur = int(pd.cut([sig.iloc[-1]], bins, labels=False)[0])
        g = j[j.b == cur]
        out[d['t']] = dict(sig=r4(sig.iloc[-1], 2), p_up=r4((g.fwd > 0).mean(), 3), avg=r4(g.fwd.mean(), 4), n=int(len(g)), base_p=r4((j.fwd > 0).mean(), 3), base_avg=r4(j.fwd.mean(), 4),
                           p10=r4(g.fwd.quantile(.1), 4), p90=r4(g.fwd.quantile(.9), 4))
    return out


def daily_strats(C, V, E):
    """Short-horizon strategies simulated day by day (trade at the close, 0.05% cost per side), for the day/swing and ETF traders."""
    C = C[C.index >= '2009-01-01']; V = V.reindex(C.index); E = E.reindex(C.index).ffill(limit=5)
    R = C.pct_change(fill_method=None); out, hold = {}, {}
    dv = (C * V).rolling(63, min_periods=40).median(); sma200 = C.rolling(200, min_periods=150).mean(); sma5 = C.rolling(5).mean()
    d = C.diff(); up = d.clip(lower=0).ewm(alpha=.5, adjust=False).mean(); dn = (-d.clip(upper=0)).ewm(alpha=.5, adjust=False).mean(); rsi = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    elig = (dv >= 50e6) & (C > sma200) & (C > 5)
    A_rsi, A_el, A_c, A_s5, A_r = rsi.values, elig.values, C.values, sma5.values, R.values
    pos, age, rets = {}, {}, []
    for i in range(len(C) - 1):
        # exits at today's close
        for j in list(pos):
            age[j] += 1
            if A_c[i, j] > A_s5[i, j] or age[j] >= 5 or not np.isfinite(A_c[i, j]): pos.pop(j); age.pop(j)
        # entries: RSI(2) < 5 in uptrend, up to 10 slots of 10%
        cand = np.where(A_el[i] & (A_rsi[i] < 5))[0]
        cand = [j for j in cand[np.argsort(A_rsi[i, cand])] if j not in pos][:max(0, 10 - len(pos))]
        for j in cand: pos[j] = .1; age[j] = 0
        nr = sum(.1 * (A_r[i + 1, j] if np.isfinite(A_r[i + 1, j]) else 0) for j in pos) - .0005 * .1 * len(cand) * 2
        rets.append(nr)
    out['rsi2'] = pd.Series(rets, C.index[1:])
    hold['rsi2'] = [[C.columns[j], .1] for j in pos]
    # turn of the month: S&P from the last trading day of a month to the 3rd trading day, T-bills otherwise
    spy = E['SPY'].pct_change(); bil = E['BIL'].pct_change().fillna(0)
    idx = E.index; m = pd.Series(idx.month, idx); last = m != m.shift(-1); k = m.groupby((m != m.shift()).cumsum()).cumcount()
    inm = (last.shift(1, fill_value=False) | (k <= 2)).astype(float)
    sw = inm.shift(1).fillna(0); out['tom'] = sw * spy.fillna(0) + (1 - sw) * bil - sw.diff().abs().fillna(0) * .0005
    hold['tom'] = [['SPY', 1.0]] if inm.iloc[-1] else [['BIL', 1.0]]
    # volatility targeting: S&P sized to 12% annual volatility from 20-day realised vol, between 0 and 1.5x
    rv = spy.rolling(20).std() * np.sqrt(252); ex = (0.12 / rv).clip(0, 1.5)
    exl = ex.shift(1).fillna(0); out['voltarget'] = exl * spy.fillna(0) + (1 - exl).clip(lower=0) * bil - (exl - 1).clip(lower=0) * 0.045 / 252 - exl.diff().abs().fillna(0) * .0005
    hold['voltarget'] = [['SPY', round(float(ex.iloc[-1]), 3)]] + ([['BIL', round(1 - float(ex.iloc[-1]), 3)]] if ex.iloc[-1] < 1 else [])
    # leveraged trend: 3x S&P (UPRO) while the S&P is above its 200-day average, T-bills otherwise; checked daily
    on = (E['SPY'] > E['SPY'].rolling(200).mean()).astype(float); onl = on.shift(1).fillna(0)
    out['levtrend'] = onl * E['UPRO'].pct_change().fillna(0) + (1 - onl) * bil - onl.diff().abs().fillna(0) * .0005
    hold['levtrend'] = [['UPRO', 1.0]] if on.iloc[-1] else [['BIL', 1.0]]
    return out, hold


SECT = ['XLK', 'XLF', 'XLV', 'XLE', 'XLI', 'XLY', 'XLP', 'XLU', 'XLB', 'XLRE', 'XLC']
def portfolios(C, V, E, px=None):
    if px is not None:
        add = [c for c in SECT + ['VNQ', 'HYG', 'LQD', 'TIP', 'GDX'] if c in px.columns and c not in E.columns]
        E = E.join(px[add], how='left')
    C = C[C.index >= '2009-01-01']; V = V.reindex(C.index); E = E.reindex(C.index).ffill(limit=5)
    me = C.resample('ME').last().index
    dates = [C.index[C.index <= d][-1] for d in me if (C.index <= d).any()]
    dates = [d for d in dates if d >= pd.Timestamp('2011-12-30')]
    R1 = C.pct_change(fill_method=None)
    dv = (C * V).rolling(63, min_periods=40).median()
    vol = R1.rolling(63, min_periods=50).std() * np.sqrt(252)
    sma = C.rolling(200, min_periods=150).mean()
    shp = (R1.rolling(756, min_periods=500).mean() / R1.rolling(756, min_periods=500).std()) * np.sqrt(252)
    ER = E.pct_change(fill_method=None); esma = E.rolling(200, min_periods=150).mean(); evol = ER.rolling(63).std() * np.sqrt(252)
    def stocks_at(d):
        i = C.index.get_loc(d)
        if i < 260: return None
        p = C.iloc[i]; mom = C.iloc[i - 21] / C.iloc[i - 252] - 1
        ok = (dv.iloc[i] >= 20e6) & (p > 5) & (p > sma.iloc[i]) & mom.notna() & vol.iloc[i].notna()
        return pd.DataFrame(dict(mom=mom, vol=vol.iloc[i], shp=shp.iloc[i]))[ok]
    spyR = R1['SPY'] if 'SPY' in R1 else ER['SPY']
    def w_eq(idx): return pd.Series(1 / len(idx), idx) if len(idx) else pd.Series(dtype=float)
    def build(name, d):
        i = E.index.get_loc(d); S = stocks_at(d)
        if name == 'aggr': return w_eq(S.mom.nlargest(10).index)
        if name == 'growth': return w_eq((S.mom / S.vol).nlargest(20).index)
        if name == 'quality': return w_eq(S.shp.dropna().nlargest(20).index)
        if name == 'stable':
            x = S.vol.nsmallest(20); iv = 1 / x; return iv / iv.sum()
        if name == 'balanced':
            x = S.vol.nsmallest(20); iv = 1 / x; w = iv / iv.sum() * .5
            core = 'SPY' if E['SPY'].iloc[i] > esma['SPY'].iloc[i] else 'IEF'
            w[core] = w.get(core, 0) + .3; w['IEF'] = w.get('IEF', 0) + .2; return w
        if name == 'allweather':
            a = ['SPY', 'EFA', 'TLT', 'IEF', 'GLD']; iv = 1 / evol[a].iloc[i]; w = iv / iv.sum()
            off = [k for k in a if not E[k].iloc[i] > esma[k].iloc[i]]
            if off: cash = w[off].sum(); w = w.drop(off); w['BIL'] = cash
            return w
        I = C.index.get_loc(d)
        if name == 'lowcorr':
            pool = S.assign(dv=dv.iloc[I].reindex(S.index)).nlargest(150, 'dv').index
            cm = R1[pool].iloc[I - 126:I + 1].corr().abs(); ac = (cm.sum() - 1) / (len(cm) - 1)
            pick = ac.nsmallest(20).index; iv = 1 / S.vol[pick]; return iv / iv.sum()
        if name == 'hedge':
            w = w_eq(S.mom.nlargest(10).index) * .7
            cands = ['TLT', 'IEF', 'GLD', 'BIL']; cr = {k: ER[k].iloc[i - 126:i + 1].corr(ER['SPY'].iloc[i - 126:i + 1]) for k in cands}
            h = min(cr, key=lambda k: cr[k] if pd.notna(cr[k]) else 9); w[h] = w.get(h, 0) + .3; return w
        if name == 'lowbeta':
            seg = R1.iloc[I - 252:I + 1]; m = ER['SPY'].iloc[i - 252:i + 1].values
            b = seg[S.index].apply(lambda x: np.cov(x.fillna(0), m)[0, 1]) / np.var(m)
            pick = b[b > 0].nsmallest(20).index; return w_eq(pick)
        if name == 'reversal':
            r21 = C.iloc[I] / C.iloc[I - 21] - 1; x = r21.reindex(S.index).dropna()
            return w_eq(x.nsmallest(15).index)
        if name == 'breakout':
            hi = C.iloc[I - 252:I + 1].max(); near = (C.iloc[I] / hi).reindex(S.index).dropna()
            near = near[near >= .98]; return w_eq(S.loc[near.index].mom.nlargest(15).index)
        if name == 'qualmom':
            x = S.dropna(subset=['shp']); sc = x.mom.rank(pct=True) + x.shp.rank(pct=True); return w_eq(sc.nlargest(20).index)
        if name == 'minvar':
            pool = S.vol.nsmallest(40).index; X = R1[pool].iloc[I - 252:I + 1].fillna(0).values
            S0 = np.cov(X, rowvar=False); mu = np.trace(S0) / len(S0); cov = .7 * S0 + .3 * mu * np.eye(len(S0)); inv = np.linalg.pinv(cov); w = inv.sum(1); w = np.clip(w, 0, None)
            if w.sum() <= 0: return w_eq(pool)
            w = pd.Series(w / w.sum(), pool); w = w.clip(upper=.1); w = w / w.sum(); return w[w > .002] / w[w > .002].sum()
        if name == 'sector':
            sx = [k for k in SECT if k in E and pd.notna(E[k].iloc[i]) and pd.notna(E[k].iloc[i - 126])]
            m6 = pd.Series({k: E[k].iloc[i] / E[k].iloc[i - 126] - 1 for k in sx}); top = [k for k in m6.nlargest(3).index if E[k].iloc[i] > esma[k].iloc[i]]
            w = w_eq(top) * (len(top) / 3)
            if len(top) < 3: w['IEF'] = 1 - w.sum()
            return w
        if name == 'equalsector':
            sx = [k for k in SECT if k in E and pd.notna(E[k].iloc[i])]; return w_eq(sx)
        if name == 'dualmom':
            r = {k: E[k].iloc[i] / E[k].iloc[i - 252] - 1 for k in ['SPY', 'EFA', 'BIL']}
            best = 'SPY' if r['SPY'] >= r['EFA'] else 'EFA'
            return pd.Series({best if r[best] > r['BIL'] else 'IEF': 1.0})
        if name == 'trend':
            a = [k for k in ['SPY', 'EFA', 'EEM', 'TLT', 'IEF', 'GLD', 'VNQ', 'HYG'] if k in E and pd.notna(E[k].iloc[i - 252])]
            on = [k for k in a if E[k].iloc[i] > E[k].iloc[i - 252]]; w = pd.Series(1 / len(a), on, dtype=float)
            if len(on) < len(a): w['BIL'] = 1 - w.sum()
            return w
        if name == 'riskparity':
            a = ['SPY', 'EFA', 'TLT', 'IEF', 'GLD']; iv = 1 / evol[a].iloc[i]; return iv / iv.sum()
        if name == 'sixty': return pd.Series({'SPY': .6, 'IEF': .4})
        if name == 'permanent': return pd.Series({'SPY': .25, 'TLT': .25, 'GLD': .25, 'BIL': .25})
        if name == 'qqqtrend': return pd.Series({'QQQ' if E['QQQ'].iloc[i] > esma['QQQ'].iloc[i] else 'IEF': 1.0})
        if name in ('longshort', 'shortbook'):
            p = C.iloc[I]; mom = C.iloc[I - 21] / C.iloc[I - 252] - 1
            ok = (dv.iloc[I] >= 50e6) & (p > 5) & mom.notna()
            m = mom[ok]
            if name == 'longshort':
                L = m[p[ok] > sma.iloc[I][ok]].nlargest(10).index; Sx = m[p[ok] < sma.iloc[I][ok]].nsmallest(10).index
                return pd.concat([pd.Series(.1, L), pd.Series(-.1, Sx)])
            if E['SPY'].iloc[i] < esma['SPY'].iloc[i]:
                Sx = m[p[ok] < sma.iloc[I][ok]].nsmallest(10).index; return pd.concat([pd.Series(-.1, Sx), pd.Series({'BIL': 1.0})])
            return pd.Series({'BIL': 1.0})
        if name == 'global':
            G = ['SPY', 'QQQ', 'IWM', 'EFA', 'EEM', 'EWZ', 'EWW', 'EWY', 'EWT', 'EWJ', 'EZA', 'FXI', 'INDA', 'VNM', 'EIDO', 'TUR', 'EPOL', 'ARGT', 'GLD', 'TLT']
            sc = sum(E[G].iloc[i] / E[G].iloc[i - k] - 1 for k in (63, 126, 252)) / 3
            b = E['BIL'].iloc[i] / E['BIL'].iloc[i - 252] - 1
            top = sc.dropna().nlargest(3); top = top[top > b]
            w = w_eq(top.index) * (len(top) / 3); 
            if len(top) < 3: w['BIL'] = 1 - w.sum()
            return w
    P = [('aggr', 'jax', 'Aggressive momentum', 'Top 10 liquid stocks by 12-1 momentum, uptrends only, equal weight.', 'High'),
         ('growth', 'theo', 'Growth leaders', 'Top 20 by risk-adjusted momentum (momentum ÷ volatility), uptrends only.', 'High'),
         ('quality', 'maya', 'Quality compounders', 'Top 20 by 3-year Sharpe ratio, uptrends only.', 'Medium'),
         ('global', 'lucia', 'Global rotation', 'Top 3 countries or assets by 3, 6 and 12-month momentum; T-bills when none beat cash.', 'Medium'),
         ('balanced', 'nadia', 'Balanced 50/50', '50% low-volatility stocks, 30% S&P 500 when in an uptrend (else Treasuries), 20% Treasuries.', 'Medium-low'),
         ('stable', 'grace', 'Steady stocks', '20 least volatile liquid stocks in uptrends, weighted so calmer names get more.', 'Low'),
         ('breakout', 'allie', 'New-high breakouts', 'Up to 15 stocks within 2% of their 52-week high, strongest momentum first, equal weight.', 'High'),
         ('reversal', 'dip', 'Buy the dip', 'The 15 biggest one-month losers among stocks still in long-term uptrends, held for a month.', 'High'),
         ('qqqtrend', 'tim', 'Nasdaq trend timer', 'All in the Nasdaq 100 when it is above its 200-day average, otherwise 7-10 year Treasuries.', 'Medium-high'),
         ('qualmom', 'molly', 'Quality momentum', 'Top 20 by a blend of momentum rank and 3-year Sharpe rank, uptrends only.', 'Medium-high'),
         ('sector', 'rhoda', 'Sector rotation', 'The 3 strongest of 11 S&P sectors over six months, if above their 200-day average; Treasuries otherwise.', 'Medium'),
         ('dualmom', 'mo', 'Dual momentum', 'US or international stocks, whichever is stronger over 12 months, if it beats T-bills; Treasuries otherwise.', 'Medium'),
         ('hedge', 'connie', 'Correlation hedge', '70% in the top 10 momentum stocks, 30% in whichever of long bonds, mid bonds, gold or T-bills has moved least with the S&P over six months.', 'Medium'),
         ('lowcorr', 'corey', 'Diversifier', 'The 20 liquid uptrend stocks least correlated with the other 150 most-traded stocks, calmer names weighted more.', 'Medium'),
         ('equalsector', 'evan', 'Equal-weight sectors', 'Every S&P sector fund in equal weight, rebalanced monthly. No single sector can dominate.', 'Medium'),
         ('sixty', 'sixto', 'Classic 60/40', '60% S&P 500, 40% 7-10 year Treasuries, rebalanced monthly. The pension-fund default.', 'Medium-low'),
         ('trend', 'trent', 'Multi-asset trend', 'Eight asset classes (US, international and emerging stocks, long and mid bonds, gold, real estate, junk bonds); hold each only while its 12-month return is positive, else T-bills.', 'Medium-low'),
         ('lowbeta', 'betty', 'Low beta', 'The 20 uptrend stocks that move least with the market (lowest positive beta), equal weight.', 'Low'),
         ('minvar', 'minnie', 'Minimum variance', 'From the 40 calmest stocks, the mix with the lowest expected volatility using a shrunk covariance matrix; 10% cap per name.', 'Low'),
         ('riskparity', 'risa', 'Risk parity', 'US and international stocks, long and mid Treasuries and gold, sized so each adds the same risk. Always invested.', 'Low'),
         ('permanent', 'perry', 'Permanent portfolio', 'A quarter each in stocks, long Treasuries, gold and T-bills, rebalanced monthly. Built to survive any economy.', 'Lowest'),
         ('levtrend', 'lev', 'Leveraged trend (ETF)', 'Triple-leveraged S&P 500 ETF (UPRO) while the S&P is above its 200-day average, checked daily; T-bills otherwise.', 'High'),
         ('rsi2', 'dash', 'Short-term dip buying (day/swing)', 'Buys liquid uptrend stocks when their 2-day RSI drops below 5, up to 10 positions; sells when the price closes above its 5-day average or after 5 days. Simulated daily.', 'High'),
         ('longshort', 'nate', 'Long-short momentum', 'Long the 10 strongest uptrend stocks and short the 10 weakest downtrend stocks, 100% each side. Aims to profit whatever the market does.', 'Medium'),
         ('shortbook', 'victor', 'Bear-market short book', 'Only when the S&P is below its 200-day average: short the 10 weakest liquid stocks in downtrends, collateral in T-bills. In cash otherwise.', 'Medium'),
         ('tom', 'cal', 'Turn of the month (ETF)', 'S&P 500 ETF from the last trading day of each month to the 3rd trading day of the next, when fund flows arrive; T-bills the rest of the time. Simulated daily.', 'Low'),
         ('voltarget', 'val', 'Volatility target (ETF)', 'S&P 500 ETF sized to aim for 12% annual volatility using the last 20 days: more exposure in calm markets (up to 1.5×), less in storms. Simulated daily.', 'Medium'),
         ('allweather', 'walter', 'All-weather', 'Stocks, international, long and mid Treasuries and gold weighted by inverse volatility; any asset below its 200-day average goes to T-bills.', 'Lowest')]
    DS, DH = daily_strats(C, V, E)
    allR = R1.join(ER[[c for c in ER.columns if c not in R1.columns]])
    res = {}
    spy_curve = None
    for key, tr, name, rule, risk in P:
        rets, prev, hold_now = [], pd.Series(dtype=float), None
        for k in range(len(dates) - 1):
            d0, d1 = dates[k], dates[k + 1]
            if key in DS:
                seg = DS[key][(DS[key].index > d0) & (DS[key].index <= d1)]; rets.append((d1, float((1 + seg.fillna(0)).prod() - 1))); continue
            w = build(key, d0)
            if w is None or not len(w): rets.append((d1, 0.0)); continue
            seg = allR[(allR.index > d0) & (allR.index <= d1)][w.index.intersection(allR.columns)].fillna(0)
            gr = (1 + seg).prod() - 1
            turn = (w.reindex(w.index.union(prev.index), fill_value=0) - prev.reindex(w.index.union(prev.index), fill_value=0)).abs().sum()
            rets.append((d1, float((w * gr.reindex(w.index).fillna(0)).sum() - 0.001 * turn)))
            prev = w
        hold_now = pd.Series(dict(DH[key])) if key in DS else build(key, dates[-1])
        s = pd.Series(dict(rets))
        spy = E['SPY'].reindex(dates).pct_change().iloc[1:]; spy.index = s.index
        def stats(x):
            eq = (1 + x).cumprod(); yrs = len(x) / 12
            return dict(cagr=r4(eq.iloc[-1] ** (1 / yrs) - 1), vol=r4(x.std() * np.sqrt(12)), sharpe=r4(x.mean() / x.std() * np.sqrt(12), 2), mdd=r4((eq / eq.cummax() - 1).min()))
        yr = (1 + s).groupby(s.index.year).prod() - 1; ys = (1 + spy).groupby(spy.index.year).prod() - 1
        res[key] = dict(trader=tr, name=name, rule=rule, risk=risk, full=stats(s), y3=stats(s.iloc[-36:]), y1=r4((1 + s.iloc[-12:]).prod() - 1),
                        beat_years=r4((yr > ys).mean(), 2), years=[[int(y), r4(yr[y]), r4(ys[y])] for y in yr.index],
                        curve=dict(d=[str(x.date()) for x in s.index], v=[r4(v, 3) for v in (1 + s).cumprod().values]),
                        holdings=[[t, r4(v, 4)] for t, v in hold_now.sort_values(ascending=False).items()])
        if spy_curve is None:
            spy_curve = dict(full=stats(spy), y3=stats(spy.iloc[-36:]), y1=r4((1 + spy.iloc[-12:]).prod() - 1), curve=[r4(v, 3) for v in (1 + spy).cumprod().values])
    return dict(asof=str(dates[-1].date()), start=str(dates[0].date()), spy=spy_curve, list=res)


def rotation(px):
    """Relative rotation map (JdK-style approximation): RS-ratio = smoothed price relative to its 1-year mean,
    RS-momentum = 4-week change of RS-ratio. Leading (>100, >100), weakening, lagging, improving."""
    W = px.resample('W-FRI').last().ffill()
    out = {}
    for grp, items, bench in [('Sectors', [(t, n) for t, n, *_ in MKT.SECTORS], 'SPY'), ('Countries', list(MKT.COUNTRIES), 'ACWI' if 'ACWI' in W else 'SPY')]:
        rows = []
        for t, n in items:
            if t not in W or bench not in W: continue
            rs = (W[t] / W[bench]).dropna()
            if len(rs) < 70: continue
            ratio = 100 * rs.ewm(span=10).mean() / rs.rolling(52).mean()
            mom = 100 * ratio / ratio.shift(4)
            d = pd.DataFrame({'x': ratio, 'y': mom}).dropna().iloc[-9:]
            if len(d) < 5: continue
            x, y = d.x.iloc[-1], d.y.iloc[-1]
            q = 'Leading' if x >= 100 and y >= 100 else 'Weakening' if x >= 100 else 'Lagging' if y < 100 else 'Improving'
            rows.append(dict(t=t, n=n, q=q, x=r4(x), y=r4(y), tr=[[r4(a), r4(b)] for a, b in zip(d.x, d.y)]))
        out[grp] = dict(bench=bench, rows=rows)
    return out


def pairs(C, V, n_liq=450):
    """Pairs-trading candidates among the most liquid stocks: high return correlation, a hedge ratio from a
    1-year log-price regression, a spread z-score and an AR(1) half-life. Mean reversion is not guaranteed."""
    dv = (C * V).iloc[-63:].mean().dropna()
    liq = [t for t in dv.sort_values(ascending=False).index[:n_liq] if C[t].iloc[-260:].notna().all()]
    L = np.log(C[liq].iloc[-252:]); R = L.diff().dropna()
    cor = R.corr().to_numpy(copy=True); np.fill_diagonal(cor, 0)
    cand = [(i, j, cor[i, j]) for i in range(len(liq)) for j in range(i + 1, len(liq)) if 0.8 <= cor[i, j] < 0.97]
    rows = []
    for i, j, c in cand:
        a, b = L.iloc[:, i].values, L.iloc[:, j].values
        beta, alpha = np.polyfit(b, a, 1)
        if not (0.3 < beta < 3): continue
        sp = a - beta * b - alpha
        z = (sp[-1] - sp.mean()) / sp.std()
        ds, lag = np.diff(sp), sp[:-1] - sp[:-1].mean()
        k = np.polyfit(lag, ds, 1)[0]
        if k >= 0: continue
        hl = -np.log(2) / np.log(1 + k) if k > -1 else 1
        if not (3 <= hl <= 60): continue
        # share of the year the spread crossed its mean (more crossings = more reliable reversion)
        cross = int(((sp[1:] - sp.mean()) * (sp[:-1] - sp.mean()) < 0).sum())
        zs = (sp - sp.mean()) / sp.std()
        rows.append(dict(a=liq[i], b=liq[j], c=r4(c), beta=r4(beta), z=r4(z), hl=round(hl, 1), x=cross,
                         sp=[r4(v) for v in zs[::5]]))
    rows.sort(key=lambda r: -abs(r['z']))
    act = [r for r in rows if abs(r['z']) >= 1.5][:40]
    return dict(n_liq=len(liq), n_cand=len(cand), n_ok=len(rows), rows=act, watch=[r for r in rows if abs(r['z']) < 1.5][:20])


def main():
    m = json.load(open(f'{OUT}/markets.json'))
    px = pd.read_parquet(MKT.CACHE)
    C = pd.read_parquet(f'{DATA}/close.parquet').astype(float); V = pd.read_parquet(f'{DATA}/volume.parquet').astype(float); E = pd.read_parquet(f'{DATA}/etf.parquet')
    out = dict(drivers=[[d, n] for d, n, _ in DRIVERS], episodes=[[n, a, b] for n, a, b in EPISODES])
    out['links'] = stock_links(C, px); print('links', len(out['links']))
    out['seas'] = seasonality_all(C); print('seasonality', len(out['seas']))
    out['epi'] = episodes(C, E); print('episodes', len(out['epi']))
    out['fc'] = forecasts(m, px); print('forecasts', len(out['fc']))
    out['rot'] = rotation(px); print('rotation', {k: len(v['rows']) for k, v in out['rot'].items()})
    out['pairs'] = pairs(C, V); print('pairs', out['pairs']['n_cand'], out['pairs']['n_ok'], len(out['pairs']['rows']))
    out['pf'] = portfolios(C, V, E, px); print('portfolios', {k: (v['full']['cagr'], v['full']['mdd']) for k, v in out['pf']['list'].items()}, 'SPY', out['pf']['spy']['full'])
    json.dump(MKT.clean(out), open(f'{OUT}/insights.json', 'w'), separators=(',', ':'))
    print('insights', os.path.getsize(f'{OUT}/insights.json') // 1024, 'KB')


if __name__ == '__main__':
    main()
