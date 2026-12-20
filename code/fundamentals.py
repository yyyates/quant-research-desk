"""Fundamentals snapshot (valuation, cash flow, quality, growth, analyst consensus) for the most-traded stocks
and every model-portfolio holding. Writes app/fund.json. Run after events.py:  python3 -I fundamentals.py"""
import json, os, sys, datetime as dt
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import markets as MKT
import events as EV
import yfinance as yf
OUT = MKT.OUT
K = dict(sec='sector', ind='industry', mc='marketCap', fcf='freeCashflow', pe='trailingPE', fpe='forwardPE', pm='profitMargins', roe='returnOnEquity',
         de='debtToEquity', rg='revenueGrowth', eg='earningsGrowth', pb='priceToBook', dy='dividendYield', rec='recommendationKey', tgt='targetMeanPrice',
         tlo='targetLowPrice', thi='targetHighPrice', na='numberOfAnalystOpinions', px='currentPrice', ev='enterpriseValue', ebitda='ebitda', cash='totalCash', debt='totalDebt')

def one(t):
    try:
        i = yf.Ticker(t).info or {}
        o = {k: i.get(v) for k, v in K.items()}
        if not o.get('mc'): return t, None
        if o.get('fcf') and o['mc']: o['fcfy'] = o['fcf'] / o['mc']
        if o.get('dy') is not None: o['dy'] = o['dy'] / 100  # yfinance reports dividendYield in percent
        return t, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in o.items() if v is not None}
    except Exception:
        return t, None

def main():
    ts = EV.tickers()
    with ThreadPoolExecutor(8) as ex: F = {t: f for t, f in ex.map(one, ts) if f}
    json.dump(MKT.clean(dict(asof=str(dt.date.today()), n=len(ts), f=F)), open(f'{OUT}/fund.json', 'w'), separators=(',', ':'))
    print('fundamentals', len(ts), 'got', len(F))

if __name__ == '__main__':
    main()
