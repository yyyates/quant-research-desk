"""Cross-asset market desks for the research app: sectors, industries, commodities, rates, FX, crypto, volatility, world indices.
Also runs the growth radar over every stock in close.parquet.
Writes app/markets.json. Run: python3 -I markets.py [--skip-download]
Research only, not financial advice. Places no trades."""
import pandas as pd, numpy as np, json, os, sys, warnings
warnings.filterwarnings('ignore')
BASE = '/mnt/project-files/quant-model'; DATA = f'{BASE}/data'; OUT = f'{BASE}/app'
CACHE = f'{DATA}/markets.parquet'; HOLD = f'{DATA}/sector_holdings.json'

# key, ticker, name, group, drivers (tickers whose moves we test against), related stocks, what moves the price (fundamentals)
SECTORS = [
 ('XLK', 'Technology', ['QQQ', '^TNX', 'SMH'], 'AI and cloud spending, chip cycle, long-term interest rates (higher rates hit long-duration growth stocks), enterprise IT budgets.'),
 ('XLF', 'Financials', ['^TNX', '^IRX', 'KRE'], 'Shape of the yield curve (banks borrow short and lend long), credit losses, loan growth, capital markets activity, regulation.'),
 ('XLV', 'Health care', ['SPY', 'XBI'], 'Drug pricing policy, patent cliffs, FDA approvals, GLP-1 obesity drug demand, hospital volumes. Defensive in downturns.'),
 ('XLE', 'Energy', ['CL=F', 'NG=F', 'DX-Y.NYB'], 'Oil and gas prices, OPEC+ output, US shale capex discipline, refining margins, buybacks and dividends.'),
 ('XLI', 'Industrials', ['SPY', 'HG=F', 'ITA'], 'Manufacturing PMIs, infrastructure and defense spending, reshoring, freight volumes, aerospace demand.'),
 ('XLY', 'Consumer discretionary', ['SPY', '^TNX', 'XRT'], 'Consumer spending, jobs and wages, gas prices, mortgage rates (housing), Amazon and Tesla dominate the fund.'),
 ('XLP', 'Consumer staples', ['SPY', '^TNX'], 'Input costs (grains, packaging), pricing power, private-label competition. Defensive and bond-like.'),
 ('XLU', 'Utilities', ['^TNX', 'NG=F'], 'Interest rates (bond-like dividends), natural gas fuel costs, data-center power demand, rate cases with regulators.'),
 ('XLB', 'Materials', ['HG=F', 'GC=F', 'DX-Y.NYB'], 'China construction and stimulus, copper, steel and chemicals prices, the dollar.'),
 ('XLRE', 'Real estate', ['^TNX', 'SPY'], 'Interest rates and cap rates, office vacancies, data-center and warehouse demand, refinancing walls.'),
 ('XLC', 'Communication services', ['QQQ', 'SPY'], 'Digital ad spending (Meta, Alphabet), streaming subscriber growth, AI search competition, telecom pricing.'),
]
INDUSTRIES = [('SMH', 'Semiconductors'), ('IGV', 'Software'), ('XBI', 'Biotech'), ('KRE', 'Regional banks'), ('ITA', 'Aerospace and defense'),
              ('ITB', 'Homebuilders'), ('XRT', 'Retail'), ('JETS', 'Airlines'), ('TAN', 'Solar'), ('URA', 'Uranium'), ('GDX', 'Gold miners'),
              ('XOP', 'Oil and gas producers'), ('OIH', 'Oil services'), ('LIT', 'Lithium and batteries'), ('COPX', 'Copper miners'), ('ARKK', 'Disruptive innovation')]
COMMODITIES = [
 ('CL=F', 'WTI crude oil', 'Energy', ['DX-Y.NYB', 'SPY', 'BZ=F', 'XLE'], ['XOM', 'CVX', 'COP', 'OXY', 'DVN', 'EOG'],
  ['OPEC+ production quotas and spare capacity', 'US shale output and rig counts', 'Weekly EIA inventory reports (Wednesdays)', 'Global growth, especially China and India demand',
   'Geopolitics in the Middle East and Russia', 'The US dollar (oil is priced in dollars)', 'Strategic Petroleum Reserve releases or refills']),
 ('BZ=F', 'Brent crude', 'Energy', ['CL=F', 'DX-Y.NYB', 'SPY'], ['SHEL', 'BP', 'TTE', 'XOM'],
  ['Global seaborne supply, OPEC+ and North Sea output', 'Shipping disruptions (Red Sea, Strait of Hormuz)', 'European and Asian demand', 'Sanctions on Russian and Iranian oil']),
 ('NG=F', 'Natural gas', 'Energy', ['CL=F', 'XLU'], ['EQT', 'AR', 'CTRA', 'LNG', 'RRC'],
  ['Weather: winter heating and summer cooling demand', 'Weekly EIA storage report (Thursdays) vs the 5-year average', 'LNG export capacity and feed-gas flows',
   'Associated gas from oil drilling', 'Power demand from data centers', 'Hurricanes in the Gulf of Mexico']),
 ('RB=F', 'Gasoline', 'Energy', ['CL=F', 'XLY'], ['VLO', 'MPC', 'PSX'], ['Crude prices', 'Refinery outages and utilisation', 'Summer driving season', 'Seasonal blend switch (spring)']),
 ('HO=F', 'Heating oil and diesel', 'Energy', ['CL=F', 'NG=F'], ['VLO', 'MPC', 'PSX'], ['Crude prices', 'Winter weather in the Northeast', 'Trucking and freight activity', 'Refinery capacity and exports to Europe']),
 ('GC=F', 'Gold', 'Metals', ['DX-Y.NYB', '^TNX', 'SPY', 'SI=F'], ['NEM', 'GOLD', 'AEM', 'GDX', 'WPM'],
  ['Real interest rates (gold pays no yield, so falling real rates help)', 'The US dollar', 'Central bank buying (China, India, Poland, Turkey)',
   'Safe-haven demand during crises', 'ETF flows', 'Inflation expectations']),
 ('SI=F', 'Silver', 'Metals', ['GC=F', 'HG=F', 'DX-Y.NYB'], ['PAAS', 'AG', 'WPM', 'HL'], ['Gold prices', 'Solar panel and electronics demand (about half of use is industrial)', 'Mine supply (mostly a by-product of lead, zinc and copper)', 'The dollar']),
 ('HG=F', 'Copper', 'Metals', ['FXI', 'DX-Y.NYB', 'SPY'], ['FCX', 'SCCO', 'TECK', 'COPX'],
  ['China property and grid spending (about half of world demand)', 'Electrification: EVs, grids and data centers', 'Mine disruptions in Chile, Peru and Congo', 'Exchange inventories (LME, COMEX, Shanghai)', 'Tariffs']),
 ('PL=F', 'Platinum', 'Metals', ['GC=F', 'PA=F'], ['SBSW', 'PLG'], ['South African mine output and power cuts', 'Diesel catalytic converters', 'Hydrogen fuel cells', 'Jewellery demand in China']),
 ('PA=F', 'Palladium', 'Metals', ['PL=F', 'GC=F'], ['SBSW'], ['Gasoline car catalytic converters (falls as EVs grow)', 'Russian supply (Nornickel, about 40%)', 'Recycling']),
 ('ZC=F', 'Corn', 'Grains', ['ZS=F', 'ZW=F', 'CL=F', 'DX-Y.NYB'], ['ADM', 'BG', 'DE', 'CTVA', 'MOS'],
  ['US Midwest weather in the growing season (June to August)', 'USDA WASDE reports (monthly) and acreage reports', 'Ethanol demand (about a third of US corn)', 'Exports to China and Mexico', 'Brazil safrinha crop', 'Fertiliser costs']),
 ('ZW=F', 'Wheat', 'Grains', ['ZC=F', 'DX-Y.NYB'], ['ADM', 'BG'], ['Black Sea exports (Russia and Ukraine)', 'Drought in the US Plains, Australia, Argentina', 'USDA reports', 'Export tenders from Egypt and others']),
 ('ZS=F', 'Soybeans', 'Grains', ['ZC=F', 'DX-Y.NYB', 'CL=F'], ['ADM', 'BG', 'DE'], ['Chinese import demand and trade policy', 'Brazil and Argentina harvests', 'Renewable diesel (soybean oil) demand', 'US weather']),
 ('KC=F', 'Coffee', 'Softs', ['DX-Y.NYB'], ['SBUX', 'KDP', 'NSRGY'], ['Brazil weather (frost, drought) and Vietnam robusta crop', 'Brazilian real exchange rate', 'Exchange-certified stocks', 'EU deforestation rules']),
 ('SB=F', 'Sugar', 'Softs', ['CL=F', 'DX-Y.NYB'], ['ADM'], ['Brazil cane crush and the ethanol vs sugar mix (tied to oil prices)', 'India monsoon and export policy', 'Thai output']),
 ('CC=F', 'Cocoa', 'Softs', ['DX-Y.NYB'], ['HSY', 'MDLZ'], ['West African crops (Ivory Coast and Ghana, about 60%)', 'Weather and crop disease', 'Grinding data (demand)', 'Farmgate price policy']),
 ('CT=F', 'Cotton', 'Softs', ['DX-Y.NYB', 'CL=F'], ['LEVI', 'HBI'], ['Texas weather', 'Chinese demand and reserves', 'Polyester prices (oil)', 'USDA reports']),
 ('LE=F', 'Live cattle', 'Livestock', ['ZC=F'], ['TSN', 'MCD'], ['Herd size (multi-year cattle cycle)', 'Feed costs (corn)', 'Beef demand and grilling season', 'Drought forcing herd liquidation']),
 ('HE=F', 'Lean hogs', 'Livestock', ['ZC=F', 'ZS=F'], ['TSN', 'SFD'], ['Hog herd and disease (African swine fever)', 'Feed costs', 'Exports to Mexico, China, Japan', 'Seasonal summer demand']),
]
RATES = [('^IRX', '3-month T-bill yield'), ('^FVX', '5-year Treasury yield'), ('^TNX', '10-year Treasury yield'), ('^TYX', '30-year Treasury yield'),
         ('SHY', '1-3y Treasury fund'), ('IEF', '7-10y Treasury fund'), ('TLT', '20y+ Treasury fund'), ('TIP', 'Inflation-protected (TIPS)'),
         ('LQD', 'Investment-grade corporate'), ('HYG', 'High-yield corporate'), ('EMB', 'Emerging market bonds')]
FX = [('DX-Y.NYB', 'US dollar index'), ('EURUSD=X', 'Euro'), ('JPY=X', 'Yen per dollar'), ('GBPUSD=X', 'British pound'), ('CNY=X', 'Yuan per dollar'),
      ('INR=X', 'Rupee per dollar'), ('MXN=X', 'Peso per dollar'), ('BRL=X', 'Real per dollar'), ('AUDUSD=X', 'Australian dollar'), ('CHF=X', 'Franc per dollar'), ('ZAR=X', 'Rand per dollar')]
CRYPTO = [('BTC-USD', 'Bitcoin'), ('ETH-USD', 'Ethereum'), ('SOL-USD', 'Solana'), ('XRP-USD', 'XRP'), ('IBIT', 'Bitcoin ETF (IBIT)'), ('COIN', 'Coinbase'), ('MSTR', 'Strategy (bitcoin treasury)')]
INDICES = [('^GSPC', 'S&P 500'), ('^NDX', 'Nasdaq 100'), ('^DJI', 'Dow Jones'), ('^RUT', 'Russell 2000'), ('^STOXX50E', 'Euro Stoxx 50'), ('^FTSE', 'FTSE 100'),
           ('^GDAXI', 'DAX'), ('^N225', 'Nikkei 225'), ('^HSI', 'Hang Seng'), ('000001.SS', 'Shanghai'), ('^BSESN', 'Sensex (India)'), ('^BVSP', 'Bovespa (Brazil)'), ('^KS11', 'Kospi')]
COUNTRIES = [('EWJ', 'Japan'), ('EWG', 'Germany'), ('EWU', 'United Kingdom'), ('EWQ', 'France'), ('EWC', 'Canada'), ('EWA', 'Australia'), ('EWI', 'Italy'),
             ('EWP', 'Spain'), ('EWL', 'Switzerland'), ('EWN', 'Netherlands'), ('EWD', 'Sweden'), ('INDA', 'India'), ('MCHI', 'China'), ('KWEB', 'China internet'),
             ('EWT', 'Taiwan'), ('EWY', 'South Korea'), ('EWH', 'Hong Kong'), ('EWS', 'Singapore'), ('EWZ', 'Brazil'), ('EWW', 'Mexico'), ('ARGT', 'Argentina'),
             ('ECH', 'Chile'), ('EPU', 'Peru'), ('KSA', 'Saudi Arabia'), ('UAE', 'United Arab Emirates'), ('TUR', 'Turkey'), ('EPOL', 'Poland'), ('EZA', 'South Africa'),
             ('AFK', 'Africa'), ('VNM', 'Vietnam'), ('EIDO', 'Indonesia'), ('THD', 'Thailand'), ('EPHE', 'Philippines'), ('EIS', 'Israel'), ('GREK', 'Greece')]
VOL = [('^VIX', 'VIX (S&P 30-day implied vol)'), ('^VIX3M', 'VIX 3-month'), ('^VVIX', 'Vol of VIX'), ('^OVX', 'Oil volatility'), ('^GVZ', 'Gold volatility')]
EXTRA = ['SPY', 'QQQ', 'FXI', 'VNQ']


def all_tickers():
    t = [s[0] for s in SECTORS] + [s[0] for s in INDUSTRIES] + [c[0] for c in COMMODITIES] + [x[0] for x in RATES + FX + CRYPTO + INDICES + VOL + COUNTRIES] + EXTRA
    for c in COMMODITIES: t += c[3]
    for s in SECTORS: t += s[2]
    return sorted(set(t))


def download(full=False):
    import yfinance as yf
    tick = all_tickers()
    old = pd.read_parquet(CACHE) if os.path.exists(CACHE) and not full else None
    start = '2008-01-01' if old is None else (old.index[-1] - pd.Timedelta(days=10)).strftime('%Y-%m-%d')
    need = tick if old is None else [t for t in tick if t in old.columns]
    new = [t for t in tick if old is not None and t not in old.columns]
    frames = []
    for chunk, st in ((need, start), (new, '2008-01-01')):
        for i in range(0, len(chunk), 60):
            d = yf.download(chunk[i:i + 60], start=st, progress=False, auto_adjust=True, threads=True)
            if len(d): frames.append(d['Close'] if isinstance(d.columns, pd.MultiIndex) else d[['Close']].rename(columns={'Close': chunk[i]}))
    px = pd.concat(frames, axis=1) if frames else pd.DataFrame()
    px = px.loc[:, ~px.columns.duplicated()]
    if old is not None:
        px = old.combine_first(px).fillna(px) if len(px) else old
        px.update(pd.concat(frames, axis=1).loc[:, lambda d: ~d.columns.duplicated()])
    px = px.sort_index(); px.index = pd.to_datetime(px.index).tz_localize(None)
    px.to_parquet(CACHE)
    # sector fund top holdings (weekly is plenty; refresh if missing or older than 6 days)
    if not os.path.exists(HOLD) or (pd.Timestamp.now().timestamp() - os.path.getmtime(HOLD)) > 6 * 86400:
        H = {}
        for e in [s[0] for s in SECTORS] + [s[0] for s in INDUSTRIES]:
            try:
                th = yf.Ticker(e).funds_data.top_holdings
                H[e] = [[str(i), str(r.get('Name', '')), float(r.get('Holding Percent', 0))] for i, r in th.iterrows()]
            except Exception as ex:
                print('holdings', e, ex)
        if H: json.dump(H, open(HOLD, 'w'))
    return px


def r4(x, nd=4):
    try:
        x = float(x)
    except Exception:
        return None
    return round(x, nd) if np.isfinite(x) else None


def stats(s, rate=False):
    """Standard desk stats for one daily series. rate=True for yields: changes in points instead of % returns."""
    s = s.dropna()
    if len(s) < 30: return None
    last = s.iloc[-1]; dt = s.index[-1]
    def ch(days):
        past = s[s.index <= dt - pd.Timedelta(days=days)]
        if not len(past): return None
        return r4(last - past.iloc[-1], 3) if rate else r4(last / past.iloc[-1] - 1)
    ytd0 = s[s.index < pd.Timestamp(dt.year, 1, 1)]
    r = s.pct_change().dropna() if not rate else s.diff().dropna()
    sma50 = s.iloc[-50:].mean(); sma200 = s.iloc[-200:].mean() if len(s) >= 200 else np.nan
    y1 = s.iloc[-252:]
    z = (last - y1.mean()) / y1.std() if y1.std() > 0 else np.nan
    d = s.diff(); up = d.clip(lower=0).ewm(alpha=1 / 14).mean().iloc[-1]; dn = (-d.clip(upper=0)).ewm(alpha=1 / 14).mean().iloc[-1]
    rsi = 100 - 100 / (1 + up / dn) if dn > 0 else 100
    vol = r.iloc[-63:].std() * np.sqrt(252)
    out = dict(last=r4(last, 4), d1=r4(last - s.iloc[-2], 3) if rate else r4(last / s.iloc[-2] - 1), w1=ch(7), m1=ch(30), m3=ch(91), y1=ch(365),
               ytd=(r4(last - ytd0.iloc[-1], 3) if rate else r4(last / ytd0.iloc[-1] - 1)) if len(ytd0) else None,
               above200=None if not np.isfinite(sma200) else bool(last > sma200), d200=None if not np.isfinite(sma200) else (r4(last - sma200, 3) if rate else r4(last / sma200 - 1)),
               above50=bool(last > sma50), z1y=r4(z, 2), rsi=r4(rsi, 0), vol=None if rate else r4(vol), hi52=r4(y1.max(), 4), lo52=r4(y1.min(), 4), date=str(dt.date()))
    if not rate:
        e = s.iloc[-756:]; out['mdd3'] = r4((e / e.cummax() - 1).min())
        # time-series momentum score: average sign of 1, 3, 6, 12-month returns (the trend-following signal CTAs use)
        sg = [np.sign(last / s.iloc[-k - 1] - 1) for k in (21, 63, 126, 252) if len(s) > k]
        out['tsmom'] = r4(np.mean(sg), 2) if sg else None
    return out


def seasonality(s):
    m = s.dropna().resample('ME').last().pct_change().dropna().iloc[-180:]  # up to 15 years
    if len(m) < 36: return None
    g = m.groupby(m.index.month)
    return dict(avg=[r4(g.mean().get(i, np.nan)) for i in range(1, 13)], hit=[r4((g.apply(lambda x: (x > 0).mean())).get(i, np.nan), 2) for i in range(1, 13)], years=int(len(m) / 12))


def weekly(s, n=157):
    w = s.dropna().resample('W-FRI').last().iloc[-n:]
    return dict(d=[str(x.date()) for x in w.index], v=[float(f'{v:.5g}') for v in w.values])


def drivers(px, t, drv):
    out = []
    w = px.resample('W-FRI').last()
    for d in drv:
        if d not in w.columns or t not in w.columns: continue
        a = w[t].pct_change(); b = w[d].diff() if d.startswith('^') and d in ('^TNX', '^IRX', '^FVX', '^TYX') else w[d].pct_change()
        j = pd.concat([a, b], axis=1).dropna()
        j1, j3 = j.iloc[-52:], j.iloc[-156:]
        if len(j1) < 30: continue
        c1, c3 = j1.corr().iloc[0, 1], j3.corr().iloc[0, 1]
        beta = np.cov(j3.iloc[:, 0], j3.iloc[:, 1])[0, 1] / j3.iloc[:, 1].var() if j3.iloc[:, 1].var() > 0 else np.nan
        out.append(dict(t=d, c1=r4(c1, 2), c3=r4(c3, 2), beta=r4(beta, 2)))
    return out


def growth_radar(SC):
    """Daily growth scan over every stock: Minervini trend template, accelerating momentum, volume surge, post-gap drift."""
    C = pd.read_parquet(f'{DATA}/close.parquet').iloc[-300:]; V = pd.read_parquet(f'{DATA}/volume.parquet').reindex(C.index)
    last = C.iloc[-1]; ok = last.notna() & (C.notna().sum() >= 260)
    C = C.loc[:, ok]; V = V.loc[:, ok]; last = C.iloc[-1]
    s50, s150, s200 = C.iloc[-50:].mean(), C.iloc[-150:].mean(), C.iloc[-200:].mean(); s200_1m = C.iloc[-221:-21].mean()
    hi, lo = C.iloc[-252:].max(), C.iloc[-252:].min()
    r12 = last / C.iloc[-253] - 1; r3 = last / C.iloc[-64] - 1; r1 = last / C.iloc[-22] - 1; r6 = last / C.iloc[-127] - 1
    rs = (0.4 * r3 + 0.2 * r6 + 0.4 * r12).rank(pct=True)  # IBD-style relative strength, weighted to the last quarter
    dv = (C * V); dvm = dv.iloc[-63:].median()
    vsurge = V.iloc[-20:].mean() / V.iloc[-250:].mean()
    R = C.pct_change(); VR = V / V.rolling(50, min_periods=30).mean().shift(1)
    gap = ((R > 0.07) & (VR > 2.5)).iloc[-42:]
    tmpl = (last > s150) & (last > s200) & (s150 > s200) & (s200 > s200_1m) & (s50 > s150) & (last > s50) & (last >= 1.3 * lo) & (last >= 0.75 * hi) & (rs >= 0.7)
    accel = (r3 * 4 > r12) & (r1 > 0)
    rows = []
    for t in C.columns:
        if not np.isfinite(last[t]) or last[t] < 5 or not (dvm.get(t, 0) >= 5e6): continue
        why = []
        if tmpl[t]: why.append('Passes the trend template (stage-2 uptrend)')
        if accel[t] and r3[t] > 0.15: why.append(f'Momentum accelerating: {r3[t]*100:.0f}% in 3 months')
        if vsurge[t] > 1.5 and r1[t] > 0: why.append(f'Volume {vsurge[t]:.1f}x normal with price rising')
        g = gap[t][gap[t]]
        if len(g):
            gd = g.index[-1]; gp = C.at[gd, t]
            if last[t] >= gp: why.append(f'Gapped up on heavy volume {gd.strftime("%b %d")} and has held the gain')
        if last[t] >= 0.98 * hi[t]: why.append('At a 52-week high')
        pts = 3 * tmpl[t] + 2 * (accel[t] and r3[t] > 0.15) + (vsurge[t] > 1.5 and r1[t] > 0) + 2 * (len(why) and any('Gapped' in w for w in why)) + (last[t] >= 0.98 * hi[t]) + 3 * rs[t]
        if len(why) >= 2:
            sc = SC.loc[t] if t in SC.index else None
            rows.append(dict(t=t, pts=r4(pts, 2), rs=r4(rs[t] * 100, 0), r3=r4(r3[t]), r12=r4(r12[t]), vs=r4(vsurge[t], 2), price=r4(last[t], 2),
                             dvol=r4(dvm[t] / 1e6, 1), why=why, score=None if sc is None else r4(sc.score, 1), verdict=None if sc is None else sc.verdict))
    rows.sort(key=lambda x: -x['pts'])
    return dict(n_scanned=int(len(C.columns)), n_template=int(tmpl.sum()), rows=rows[:80])


def distress_radar():
    """Price-only failure-risk score for every stock, inspired by Campbell, Hilscher and Szilagyi (2008, 'In Search of Distress Risk').
    Their model's market inputs: weighted 12-month excess return (lower = riskier), 3-month volatility (higher = riskier), low share price.
    We add depth of drawdown from the 2-year high. Score = average percentile rank of the four. Accounting inputs (leverage, profitability, cash) are not available here."""
    C = pd.read_parquet(f'{DATA}/close.parquet').iloc[-520:]
    last = C.iloc[-1]; C = C.loc[:, last.notna() & (C.notna().sum() >= 260)]; last = C.iloc[-1]
    R = C.pct_change(fill_method=None); mkt = R.mean(axis=1)
    M = (1 + R).resample('ME').prod() - 1; Mm = (1 + mkt).resample('ME').prod() - 1
    ex = np.log1p(M.clip(lower=-0.99)).sub(np.log1p(Mm), axis=0).iloc[-13:-1]
    w = np.array([2 ** (-k / 3) for k in range(12)][::-1]); w = w / w.sum()
    exret = (ex.values * w[:, None]).sum(axis=0); exret = pd.Series(exret, ex.columns)
    sig = R.iloc[-63:].std() * np.sqrt(252); lp = np.log(last.clip(upper=15)); dd = last / C.max() - 1
    F = pd.DataFrame(dict(exret=exret, sig=sig, lp=lp, dd=dd)).dropna()
    sc = (F.exret.rank(pct=True, ascending=False) + F.sig.rank(pct=True) + F.lp.rank(pct=True, ascending=False) + F.dd.rank(pct=True, ascending=False)) / 4
    pct = sc.rank(pct=True)
    V = pd.read_parquet(f'{DATA}/volume.parquet').reindex(index=C.index, columns=C.columns)
    dv = (C * V).iloc[-63:].median()
    liquid = [t for t in pct.sort_values(ascending=False).index if dv.get(t, 0) >= 5e6 and last[t] >= 1]
    rows = []
    for t in liquid[:60]:
        f = F.loc[t]; why = []
        if f.dd < -0.5: why.append(f'down {abs(f.dd)*100:.0f}% from its 2-year high')
        if f.sig > 0.8: why.append(f'volatility {f.sig*100:.0f}% a year')
        if f.exret < -0.05: why.append('lagging the market month after month')
        if last[t] < 5: why.append(f'share price ${last[t]:.2f}' + (' (delisting risk under $1)' if last[t] < 1 else ''))
        rows.append(dict(t=t, pct=r4(pct[t], 3), price=r4(last[t], 2), dd=r4(f.dd), vol=r4(f.sig), dvol=r4(dv.get(t, 0) / 1e6, 1), why=why))
    return dict(rows=rows, n=int(len(pct)), all={t: r4(v, 2) for t, v in pct.items()})


def clean(o):
    if isinstance(o, dict): return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [clean(v) for v in o]
    if isinstance(o, (float, np.floating)): return float(o) if np.isfinite(o) else None
    if isinstance(o, np.integer): return int(o)
    if isinstance(o, np.bool_): return bool(o)
    return o


def main(skip=False):
    os.makedirs(OUT, exist_ok=True)
    px = pd.read_parquet(CACHE) if skip and os.path.exists(CACHE) else download('--full' in sys.argv)
    px = px[px.index <= px['SPY'].dropna().index[-1] + pd.Timedelta(days=3)]
    H = json.load(open(HOLD)) if os.path.exists(HOLD) else {}
    SC = pd.read_parquet(f'{DATA}/scorecard.parquet')
    def sc(t):
        if t not in SC.index: return None
        r = SC.loc[t]; return dict(score=r4(r.score, 1), verdict=r.verdict, r1y=r4(r.get('ret_1y')))
    spy = px['SPY']
    def rs(t):  # relative strength vs S&P 500
        a = px[t].dropna(); b = spy.reindex(a.index)
        return dict(m3=r4((a.iloc[-1] / a.iloc[-64]) / (b.iloc[-1] / b.iloc[-64]) - 1) if len(a) > 64 else None,
                    m6=r4((a.iloc[-1] / a.iloc[-127]) / (b.iloc[-1] / b.iloc[-127]) - 1) if len(a) > 127 else None)
    def asset(t, name, group, rate=False, **kw):
        if t not in px.columns or px[t].dropna().empty: return None
        st = stats(px[t], rate)
        if st is None: return None
        return dict(t=t, name=name, group=group, rate=rate, s=st, w=weekly(px[t]), **kw)
    desks = []
    for t, name, drv, why in SECTORS:
        hold = [[h[0], h[1], r4(h[2], 4), sc(h[0])] for h in H.get(t, [])]
        a = asset(t, name, 'Sectors', rs=rs(t), drivers=drivers(px, t, drv), why=why, holdings=hold, seas=seasonality(px[t]))
        if a: desks.append(a)
    for t, name in INDUSTRIES:
        hold = [[h[0], h[1], r4(h[2], 4), sc(h[0])] for h in H.get(t, [])]
        a = asset(t, name, 'Industries', rs=rs(t), drivers=drivers(px, t, ['SPY', '^TNX']), holdings=hold)
        if a: desks.append(a)
    for t, name, grp, drv, rel, why in COMMODITIES:
        a = asset(t, name, 'Commodities', sub=grp, drivers=drivers(px, t, drv), related=[[x, sc(x)] for x in rel], whylist=why, seas=seasonality(px[t]))
        if a: desks.append(a)
    for t, name in RATES:
        a = asset(t, name, 'Rates and bonds', rate=t.startswith('^'))
        if a: desks.append(a)
    for t, name in FX:
        a = asset(t, name, 'Currencies')
        if a: desks.append(a)
    for t, name in CRYPTO:
        a = asset(t, name, 'Crypto', drivers=drivers(px, t, ['QQQ', 'DX-Y.NYB', 'GC=F']))
        if a: desks.append(a)
    for t, name in INDICES:
        a = asset(t, name, 'World indices')
        if a: desks.append(a)
    for t, name in COUNTRIES:
        a = asset(t, name, 'Countries', rs=rs(t), drivers=drivers(px, t, ['SPY', 'DX-Y.NYB', 'EEM']))
        if a: desks.append(a)
    for t, name in VOL:
        a = asset(t, name, 'Volatility')
        if a: desks.append(a)
    # macro dashboard
    def L(t): return float(px[t].dropna().iloc[-1]) if t in px.columns and px[t].notna().any() else None
    macro = dict(curve_10y_3m=r4((L('^TNX') or 0) - (L('^IRX') or 0), 2), curve_30y_5y=r4((L('^TYX') or 0) - (L('^FVX') or 0), 2),
                 vix=r4(L('^VIX'), 2), vix_term=r4(L('^VIX') / L('^VIX3M'), 3) if L('^VIX3M') else None,
                 credit=r4(px['HYG'].pct_change(63).iloc[-1] - px['IEF'].pct_change(63).iloc[-1], 4) if 'HYG' in px else None,
                 copper_gold=r4(L('HG=F') / L('GC=F') * 1000, 3) if L('GC=F') else None)
    cg = (px['HG=F'] / px['GC=F']).dropna()
    macro['copper_gold_hist'] = weekly(cg * 1000, 260)
    cv = (px['^TNX'] - px['^IRX']).dropna(); macro['curve_hist'] = weekly(cv, 520)
    # cross-asset correlation (1y weekly)
    keys = ['SPY', 'QQQ', 'TLT', 'GC=F', 'CL=F', 'HG=F', 'DX-Y.NYB', 'BTC-USD', 'EEM', 'HYG']
    wk = px[[k for k in keys if k in px.columns]].resample('W-FRI').last().pct_change().iloc[-52:]
    corr = dict(k=list(wk.columns), m=[[r4(v, 2) for v in row] for row in wk.corr().values])
    news = json.load(open(f'{DATA}/news.json')) if os.path.exists(f'{DATA}/news.json') else {'items': []}
    data = dict(asof=str(spy.dropna().index[-1].date()), news=news, desks=desks, macro=macro, corr=corr, radar=growth_radar(SC), distress=distress_radar())
    json.dump(clean(data), open(f'{OUT}/markets.json', 'w'), separators=(',', ':'), allow_nan=False)
    print('markets', data['asof'], len(desks), 'desks; radar', len(data['radar']['rows']), 'of', data['radar']['n_scanned'], os.path.getsize(f'{OUT}/markets.json') // 1024, 'KB')


if __name__ == '__main__':
    main('--skip-download' in sys.argv)
