"""Builds quant_portfolio_tracker_v2.xlsx from the daily pipeline outputs.

Tabs are grouped in three bands (tab colours match):
  TODAY        Dashboard, Paper Portfolio, My Account
  RESEARCH     Ticker Lab, Top Picks, Global & EM, Future Investments, Scorecard
  METHODOLOGY  Backtest, Metrics & Equations, How It Works
LiveData is a hidden helper tab for the Ticker Lab's live (Excel 365) formulas.

Cells the person types into (yellow, blue text) are read back by pipeline.load_inputs()
before each rebuild, so their positions are fixed here:
  Dashboard!C11                account value
  My Account!A6:C66            month end / deposit / account value
  Ticker Lab!B6:F6             tickers to compare
  Ticker Lab!A{QUEUE_FIRST_ROW}:A{QUEUE_FIRST_ROW+QUEUE_LEN-1}   test queue
"""
import pandas as pd, numpy as np, os
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.chart import LineChart, BarChart, PieChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, DataBarRule
from openpyxl.worksheet.formula import ArrayFormula
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.utils import get_column_letter as CL

BASE='/mnt/project-files/quant-model'; DATA=f'{BASE}/data'; XLSX=f'{BASE}/quant_portfolio_tracker_v2.xlsx'
QUEUE_FIRST_ROW=38; QUEUE_LEN=20      # Ticker Lab test queue (read by pipeline.load_inputs)

# ---------------------------------------------------------------- style
F_='Arial'
DARK='1F3864'; MID='2E75B6'; LIGHT='DDEBF7'; RULE='D9D9D9'
GROUP_COLOR={'TODAY':'1F3864','RESEARCH':'548235','METHODOLOGY':'7030A0'}
def fnt(**k): return Font(name=F_,**k)
def solid(c): return PatternFill('solid',fgColor=c)
BOLD=fnt(bold=True); NOTE=fnt(italic=True,color='808080',size=9); INPUT_FONT=fnt(color='0000FF',bold=True)
YEL=solid('FFFF00'); GRN=solid('C6EFCE'); RED=solid('FFC7CE'); AMB=solid('FFEB9C'); HILITE=solid('E2EFDA')
HDR=fnt(bold=True,color='FFFFFF'); HF=solid(DARK)
THIN_RULE=Border(bottom=Side(style='hair',color=RULE)); TOP_RULE=Border(top=Side(style='thin'))
PCT='0.0%'; PCT0='0%'; USD='$#,##0.00'; USD0='$#,##0'; DEC2='0.00'; SIGNED='+0.0%;-0.0%'; NEG_USD='$#,##0.00;($#,##0.00);-'

# tab name -> (group, one-line description); order here is the workbook order
TABS=[('Dashboard','TODAY',"Today's action, signals, orders sized to your balance, backtest headline."),
      ('Paper Portfolio','TODAY','Automatic $500 + $150/month account following the model vs the same deposits in SPY.'),
      ('My Account','TODAY','Optional: log your real balance each month end (yellow cells) and compare with SPY.'),
      ('Ticker Lab','RESEARCH','Type up to 5 tickers: live metrics (Excel 365) plus the full overnight model test. Queue new tickers here.'),
      ('Top Picks','RESEARCH','Machine-learning top 50; small accounts buy the top 10.'),
      ('Global & EM','RESEARCH','Momentum of 21 country and asset ETFs; the top 5 above T-bills are held.'),
      ('Future Investments','RESEARCH','Scouting watchlist (IPOs, spin-offs, Africa/EM) run through the same tests.'),
      ('Scorecard','RESEARCH','Every scored ticker with every test, sortable and filterable.'),
      ('Backtest','METHODOLOGY','2007-2026 results, out-of-sample test, yearly returns, growth and drawdown.'),
      ('Metrics & Equations','METHODOLOGY','Every hedge fund formula, what it tells us, and the values for each strategy.'),
      ('How It Works','METHODOLOGY','Methodology, research sources, known limits and the daily automation.')]

def link(cell,sheet,text):
    cell.value=text
    cell.hyperlink=Hyperlink(ref=cell.coordinate,location=f"'{sheet}'!A1",display=text)
    cell.font=fnt(color='0563C1',underline='single')
def head(ws,r,cols,c0=1,h=None):
    for i,c in enumerate(cols,c0):
        x=ws.cell(r,i,c); x.font=HDR; x.fill=HF; x.alignment=Alignment(wrap_text=True,vertical='center')
    if h: ws.row_dimensions[r].height=h
def widths(ws,w):
    for i,v in enumerate(w,1): ws.column_dimensions[CL(i)].width=v
def band(ws,r,c1,c2,text,size=16,fill=DARK,color='FFFFFF',h=30,bold=True):
    ws.merge_cells(start_row=r,start_column=c1,end_row=r,end_column=c2)
    x=ws.cell(r,c1,text); x.font=fnt(size=size,bold=bold,color=color)
    x.alignment=Alignment(horizontal='left',vertical='center',indent=1,wrap_text=True)
    for c in range(c1,c2+1): ws.cell(r,c).fill=solid(fill)
    ws.row_dimensions[r].height=h
def sheet_title(ws,title,sub,ncols,sub_h=30):
    """Row 1 title band, row 2 subtitle band, row 3 link back to the Dashboard."""
    band(ws,1,1,ncols,title)
    band(ws,2,1,ncols,sub,size=9,fill=LIGHT,color='404040',h=sub_h,bold=False)
    link(ws.cell(3,1),'Dashboard','◂ Back to Dashboard')
def section(ws,r,text,c1=1,c2=8):
    x=ws.cell(r,c1,text); x.font=fnt(bold=True,color=MID,size=11)
    for c in range(c1,c2+1): ws.cell(r,c).border=Border(bottom=Side(style='thin',color=MID))
def rules(ws,r0,r1,c1,c2):
    for r in range(r0,r1+1):
        for c in range(c1,c2+1): ws.cell(r,c).border=THIN_RULE
def put(ws,r,c,v,fmt=None,font=None,align=None):
    if isinstance(v,np.floating): v=float(v)
    if isinstance(v,float) and np.isnan(v): v=None
    x=ws.cell(r,c,v)
    if fmt: x.number_format=fmt
    if font: x.font=font
    if align: x.alignment=Alignment(horizontal=align)
    return x
def as_input(c,fmt=None):
    c.font=INPUT_FONT; c.fill=YEL
    if fmt: c.number_format=fmt
def chart_fix(ch,axes=True):
    ch.roundedCorners=False
    if ch.legend is not None: ch.legend.overlay=False
    if ch.title is not None: ch.title.overlay=False
    if axes: ch.x_axis.delete=False; ch.y_axis.delete=False
def verdict_fmt(ws,rng,good='PASS',mid='WATCH',bad='FAIL'):
    for word,f in ((good,GRN),(mid,AMB),(bad,RED)):
        if word: ws.conditional_formatting.add(rng,CellIsRule(operator='equal',formula=[f'"{word}"'],fill=f))

# ---------------------------------------------------------------- data
WATCH_NOTES={
 'AXM':('Flex AI data-center power spin-off; H1 FY27 revenue +45%','Trading Jan 4, 2027. Risk: 2 customers ~64% of revenue, ~$4.4B acquisition debt, 6-10% preferred dividends'),
 'FRVO':('Fervo Energy, geothermal power for data centers','DOE conditional loan up to $4.8B'),
 'ANT':('Anthropic, IPO Nov 19 at $83','Share unlocks Dec 15 and through 2027 (disclosure: Claude is made by Anthropic)'),
 'LYCA':('Biotech IPO Oct 23','Trial data; lockup ~Apr 2027'),'WWB':('Biotech IPO Nov 13','Pipeline updates'),
 'CBRS':('AI chip IPO, down ~48% from IPO','Earnings, customer wins'),'ORKA':('Biotech, Phase 2a psoriasis data','Phase 3 start Q1 2027'),
 'JMIA':('Pan-African e-commerce (NYSE)','Cut Q4 guidance; 2027 targets under review'),'AFK':('VanEck Africa ETF','~38% South Africa, ~11% Morocco'),
 'EZA':('iShares South Africa ETF','Contrarian JSE rebound'),'SPCX':('SpaceX, lockup ended Dec 8','Absorbing ~798M freed shares'),
 'AVAV':('AeroVironment, defense drones','Beat-and-raise Dec 9'),'PRM':('Perimeter, joined S&P 600','Index-add pops often fade'),
 'SMDS':('DS Smith spin-off','Low growth'),'INDA':('India ETF','EM growth'),'EWZ':('Brazil ETF','EM value/commodities'),
 'VNM':('Vietnam ETF','Frontier/EM growth'),'EIDO':('Indonesia ETF','EM growth'),'NVDA':('Nvidia','AI bellwether'),'PLTR':('Palantir','AI software momentum'),'AVGO':('Broadcom','AI networking')}
WATCHLIST=['AXM','FRVO','ANT','LYCA','WWB','CBRS','ORKA','SPCX','AVAV','PRM','JMIA','AFK','EZA','INDA','EWZ','VNM','EIDO','NVDA','AVGO','PLTR']
ETF_DESC={'SGOV':'0-3 month US T-bills (cash)','TQQQ':'3x daily Nasdaq-100','INDA':'India stocks','EEM':'Emerging markets','AFK':'Africa stocks','EZA':'South Africa','EWZ':'Brazil','EWW':'Mexico','EWY':'South Korea','EWT':'Taiwan','EWJ':'Japan','FXI':'China large caps','VNM':'Vietnam','EIDO':'Indonesia','TUR':'Turkey','EPOL':'Poland','ARGT':'Argentina','GLD':'Gold','TLT':'US 20+ yr Treasuries','SPY':'S&P 500','QQQ':'Nasdaq-100','IWM':'US small caps','EFA':'Developed markets ex-US'}
REGION={'SPY':'US large','QQQ':'US growth','IWM':'US small','EFA':'Developed ex-US','EEM':'Emerging markets','EWZ':'Brazil','EWW':'Mexico','EWY':'South Korea','EWT':'Taiwan','EWJ':'Japan','EZA':'South Africa','FXI':'China large','AFK':'Africa','INDA':'India','VNM':'Vietnam','EIDO':'Indonesia','TUR':'Turkey','EPOL':'Poland','ARGT':'Argentina','GLD':'Gold','TLT':'US long bonds'}
SHORT={'v1 Blend (Dec 14)':'v1 Blend','v2 Growth (60% Nasdaq 3x trend / 20% global-EM / 20% ML stocks)':'v2 Growth (recommended)','v2 Max (100% Nasdaq 3x trend)':'v2 Max (all-in Nasdaq 3x)'}

# Scorecard columns: (field, header, number format, group). Other tabs look values up by field name.
SC_COLS=[('ticker','Ticker',None,''),
 ('verdict','Verdict',None,'Model verdict'),('score','Score (0-100)','0.0','Model verdict'),
 ('price','Price ($)',USD,'Basics'),('days','Days of history','#,##0','Basics'),
 ('ml_pct','ML rank (pct)',PCT0,'Momentum & trend'),('mom_12_1','12-1 momentum',PCT0,'Momentum & trend'),('pct_52w_high','% of 52-wk high',PCT0,'Momentum & trend'),
 ('above_200d','Above 200-day',None,'Momentum & trend'),('multi_trend','Trend score (0-1)',DEC2,'Momentum & trend'),
 ('ret_1y','1-yr return',PCT0,'Return & risk'),('ann_vol','Annual vol',PCT0,'Return & risk'),('beta','Beta',DEC2,'Return & risk'),
 ('sharpe_3y','Sharpe 3y',DEC2,'Return & risk'),('maxdd_3y','Max drawdown 3y',PCT0,'Return & risk'),('worst_day_1y','Worst day 1y',PCT0,'Return & risk'),
 ('bh_cagr','Buy-hold CAGR (all history)',PCT,'200-day rule backtest'),('trend_cagr','200-day rule CAGR',PCT,'200-day rule backtest'),
 ('bh_maxdd','Buy-hold max DD',PCT0,'200-day rule backtest'),('trend_maxdd','200-day rule max DD',PCT0,'200-day rule backtest'),
 ('dollar_vol_m','$ volume/day ($M)','#,##0.0','Liquidity & flags'),('lottery','Lottery flag (10%+ day)',None,'Liquidity & flags'),('in_universe','In model universe',None,'Liquidity & flags')]
SC_COL={f:i for i,(f,_,_,_) in enumerate(SC_COLS,1)}
SC_FIRST=5

def paper(E,C,H):
    """Paper account that follows the saved daily target weights from START, with $150 on the first trading day of each month."""
    START=pd.Timestamp('2026-12-14'); px=C.join(E[[c for c in E.columns if c not in C.columns]],how='outer')
    days=px.index[px.index>=START]; days=days[px.loc[days,'SPY'].notna()] if 'SPY' in px else days
    if len(days)==0: return pd.DataFrame()
    v=500.0; spyv=500.0; w=None; rows=[]; dep_total=500.0; prev=None
    for d in days:
        if prev is not None:
            r=px.loc[d]/px.loc[prev]-1
            if w: v=v*(1+sum(wt*(0 if pd.isna(r.get(t,np.nan)) else r[t]) for t,wt in w.items()))
            spyv=spyv*(1+r['SPY'])
            if d.month!=prev.month: v+=150; spyv+=150; dep_total+=150
        key=str(d.date())
        if key in H: w=H[key]['alloc']
        elif w is None:
            ks=[k for k in H if k<=key]; w=H[max(ks)]['alloc'] if ks else {'SGOV':1.0}
        rows.append(dict(date=d,model=v,spy=spyv,deposits=dep_total,tqqq=w.get('TQQQ',0) if w else 0,cash=w.get('SGOV',0) if w else 0)); prev=d
    return pd.DataFrame(rows)

def build(sig,SC,F,ml,univ,E,H,inputs):
    R=pd.read_pickle(f'{DATA}/research.pkl'); C=pd.read_parquet(f'{DATA}/close.parquet')
    for k in ('ST','OOS','IS'): R[k]=R[k].rename(index=SHORT)
    for k in ('yrs','G','R'): R[k]=R[k].rename(columns=SHORT)
    asof=sig['date']; q=sig['qqq']; s=sig['spy']; alloc=sig['alloc']; strategies=list(R['ST'].index); ns=len(strategies)
    P=paper(E,C,H); px_all=C.join(E[[c for c in E.columns if c not in C.columns]],how='outer').ffill()

    wb=Workbook(); wb._named_styles['Normal'].font=Font(name=F_,size=10)
    ws=wb.active; ws.title=TABS[0][0]
    for name,_,_ in TABS[1:]: wb.create_sheet(name)
    for name,grp,_ in TABS: wb[name].sheet_properties.tabColor=GROUP_COLOR[grp]

    # Scorecard size and lookup helper (used by the research tabs)
    S2=SC.reset_index().sort_values('score',ascending=False,na_position='last')
    sc_last=SC_FIRST-1+len(S2); SCN=f'Scorecard!$A${SC_FIRST}:$A${sc_last}'
    def sc_lookup(field,key):
        c=CL(SC_COL[field]); return f'INDEX(Scorecard!${c}${SC_FIRST}:${c}${sc_last},MATCH({key},{SCN},0))'

    # ================================================================ Dashboard
    ws.sheet_view.showGridLines=False
    band(ws,1,1,8,'Quant Model v2  |  Growth Portfolio Dashboard',size=18,h=34)
    band(ws,2,1,8,f'Data as of {asof} close  ·  auto-updates every weekday 3:17 PM Pacific  ·  research tool, not financial advice',size=10,fill=MID,h=20,bold=False)
    qn,sn=q['on'],s['on']; tbill=alloc.get('SGOV',0)
    if not qn and not sn: action=f"STAY DEFENSIVE: hold {tbill:.0%} in T-bills (SGOV). Nasdaq needs +{q['gap']:.1%} and S&P needs +{s['gap']:.1%} to turn ON."
    elif qn and sn: action=f"FULLY INVESTED: Nasdaq trend ON at {q['exposure']:.2f}x, stock picks active. Rebalance to the orders below."
    else: action=f"PARTLY INVESTED: Nasdaq trend {'ON' if qn else 'OFF'}, S&P filter {'ON' if sn else 'OFF'}. Follow the orders below."
    ws.row_dimensions[3].height=8
    band(ws,4,1,8,"TODAY'S ACTION   "+action,size=13,fill='FFF2CC' if not (qn or sn) else 'E2EFDA',color='000000',h=40)
    ws.row_dimensions[5].height=8
    # KPI tiles: label row 6, value row 7, sub row 8
    pv=float(P['model'].iloc[-1]) if len(P) else 500.0; sv=float(P['spy'].iloc[-1]) if len(P) else 500.0; dep=float(P['deposits'].iloc[-1]) if len(P) else 500.0
    tiles=[('Paper portfolio',f'${pv:,.2f}',f'deposited ${dep:,.0f}',True),
           ('vs S&P 500 (same deposits)',f'{"+" if pv>=sv else "-"}${abs(pv-sv):,.2f}',f'SPY version ${sv:,.2f}',pv>=sv),
           ('Nasdaq trend','ON' if qn else 'OFF',f"QQQ {q['price']:.0f} vs 200-day {q['sma200']:.0f}",qn),
           ('S&P 500 trend','ON' if sn else 'OFF',f"SPY {s['price']:.0f} vs 200-day {s['sma200']:.0f}",sn)]
    for (lab,val,sub,good),c1 in zip(tiles,(1,3,5,7)):
        fillc='E2EFDA' if good else 'FCE4D6'
        for r,txt,sz,b in ((6,lab,10,False),(7,val,22,True),(8,sub,9,False)):
            ws.merge_cells(start_row=r,start_column=c1,end_row=r,end_column=c1+1); x=ws.cell(r,c1,txt)
            x.font=fnt(size=sz,bold=b,color='404040' if r!=7 else ('375623' if good else '9C0006'))
            x.alignment=Alignment(horizontal='center',vertical='center')
            for c in (c1,c1+1): ws.cell(r,c).fill=solid(fillc)
    ws.row_dimensions[6].height=18; ws.row_dimensions[7].height=36; ws.row_dimensions[8].height=16
    # inputs (C11 is read back by pipeline.load_inputs)
    section(ws,10,'YOUR INPUTS')
    ws['A11']='Account value now ($)'; ws['C11']=float(inputs.get('acct') or 500.0); as_input(ws['C11'],USD)
    ws['A12']='Next monthly deposit ($)'; ws['C12']=150; as_input(ws['C12'],USD0)
    ws['D11']='Type your balance in the yellow cell; the order sizes below recalculate.'; ws['D11'].font=NOTE
    ws['D12']='Yellow = you type. Everything else is filled by the model.'; ws['D12'].font=NOTE
    # orders
    section(ws,14,'ORDERS: WHAT TO HOLD NOW')
    head(ws,15,['Holding','What it is','Sleeve','Target weight','$ now','$ of next deposit','Last price','Shares now'],h=30)
    sleeve=lambda t:'Nasdaq 3x trend' if t=='TQQQ' else ('Cash / T-bills' if t=='SGOV' else ('Global / EM' if t in sig['global_scores'] else 'ML stocks'))
    r=16
    for t,wt in sorted(alloc.items(),key=lambda kv:-kv[1]):
        put(ws,r,1,t,font=BOLD); put(ws,r,2,ETF_DESC.get(t,'US stock (ML pick)')); put(ws,r,3,sleeve(t)); put(ws,r,4,float(wt),PCT)
        put(ws,r,5,f'=D{r}*$C$11',USD); put(ws,r,6,f'=D{r}*$C$12',USD)
        put(ws,r,7,float(px_all[t].iloc[-1]) if t in px_all else None,USD); put(ws,r,8,f'=IF(G{r}>0,E{r}/G{r},0)','0.000'); r+=1
    endalloc=r-1; rules(ws,16,endalloc,1,8)
    put(ws,r,1,'Total'); put(ws,r,4,f'=SUM(D16:D{endalloc})',PCT); put(ws,r,5,f'=SUM(E16:E{endalloc})',USD); put(ws,r,6,f'=SUM(F16:F{endalloc})',USD)
    for c in range(1,9): ws.cell(r,c).font=BOLD; ws.cell(r,c).border=TOP_RULE
    ws.conditional_formatting.add(f'D16:D{endalloc}',DataBarRule(start_type='num',start_value=0,end_type='num',end_value=1,color='5B9BD5'))
    # signals
    r+=2; section(ws,r,'SIGNALS IN DETAIL'); r+=1
    head(ws,r,['Signal','','Status','Distance to flip','What it means'],h=22); r+=1; s0=r
    sigrows=[('Nasdaq trend (QQQ vs 200-day)','ON' if qn else 'OFF',(-q['gap'] if not qn else q['price']/q['sma200']-1),'ON = hold TQQQ in the 60% Nasdaq sleeve; OFF = T-bills',qn),
             ('Nasdaq exposure (vol-managed)',f"{q['exposure']:.2f}x",None,f"min(3, 45% / {q['vol']:.0%} forecast vol); 0 when trend is OFF",q['exposure']>0),
             ('S&P trend (stock-pick filter)','ON' if sn else 'OFF',(-s['gap'] if not sn else s['price']/s['sma200']-1),'ON = buy the top 10 ML stocks with 20%; OFF = T-bills',sn),
             ('Global / EM momentum',', '.join(sig['global_picks']) or 'none',None,'Markets whose 3/6/12-month momentum beats T-bills (up to 5 held)',bool(sig['global_picks']))]
    for a,b,d_,e,good in sigrows:
        ws.merge_cells(start_row=r,start_column=1,end_row=r,end_column=2); put(ws,r,1,a)
        x=put(ws,r,3,b,font=BOLD,align='center'); x.fill=GRN if good else RED
        put(ws,r,4,d_,SIGNED,align='center'); ws.merge_cells(start_row=r,start_column=5,end_row=r,end_column=8); put(ws,r,5,e,font=NOTE); r+=1
    rules(ws,s0,r-1,1,8)
    # backtest headline
    r+=1; section(ws,r,'BACKTEST HEADLINE  (Jan 2007 to Nov 2026, after costs)'); r+=1
    head(ws,r,['Strategy','','CAGR','Out-of-sample CAGR 2015-26','Max drawdown','Sharpe','Prob. edge is real','$500+$150/mo, 10 yrs'],h=30); r+=1; b0=r
    for k in strategies:
        rec='recommended' in k
        ws.merge_cells(start_row=r,start_column=1,end_row=r,end_column=2); put(ws,r,1,k,font=BOLD if rec else None)
        vals=[(R['ST'].at[k,'CAGR'],PCT),(R['OOS'].at[k,'CAGR'],PCT),(R['ST'].at[k,'Max drawdown'],PCT),(R['ST'].at[k,'Sharpe'],DEC2),(R['ST'].at[k,'Deflated Sharpe (prob. real)'],PCT0),(R['G'][k].iloc[-1],USD0)]
        for j,(v,fm) in enumerate(vals,3): put(ws,r,j,float(v),fm)
        if rec:
            for j in range(1,9): ws.cell(r,j).fill=HILITE
        r+=1
    rules(ws,b0,r-1,1,8)
    # tab guide with links
    r+=1; section(ws,r,'GO TO A TAB'); r+=1
    for grp,color in GROUP_COLOR.items():
        put(ws,r,1,grp.title(),font=fnt(bold=True,color=color)); r+=1
        for name,g,desc in TABS:
            if g!=grp or name=='Dashboard': continue
            link(ws.cell(r,1),name,name); ws.merge_cells(start_row=r,start_column=2,end_row=r,end_column=8); put(ws,r,2,desc,font=fnt(color='595959',size=9)); r+=1
    # charts on the right (the backtest growth chart is added at J22 in the Backtest section)
    pie=PieChart(); pie.title='Target allocation now'; pie.add_data(Reference(ws,min_col=4,min_row=16,max_row=endalloc)); pie.set_categories(Reference(ws,min_col=1,min_row=16,max_row=endalloc))
    chart_fix(pie,axes=False); pie.width=12; pie.height=8.5
    pie.dataLabels=DataLabelList(); pie.dataLabels.showPercent=True
    for a in ('showVal','showSerName','showCatName','showLeaderLines'): setattr(pie.dataLabels,a,False)
    ws.add_chart(pie,'J4')
    widths(ws,[24,26,16,16,14,16,12,12,2]); ws.freeze_panes='A3'

    # ================================================================ Paper Portfolio
    pp=wb['Paper Portfolio']; pp.sheet_view.showGridLines=False
    sheet_title(pp,'Paper Portfolio: model vs S&P 500 (fully automatic)','Starts Dec 14 2026 with $500, adds $150 on the first trading day of each month and follows the model at closing prices. The SPY column puts the same deposits into SPY.',9)
    head(pp,4,['Date','Model value ($)','SPY same deposits ($)','Total deposited ($)','Model ahead of SPY ($)','Model gain on deposits','SPY gain on deposits','TQQQ weight','T-bill weight'],h=30)
    for i,row in enumerate(P.itertuples(),5):
        put(pp,i,1,row.date.to_pydatetime(),'yyyy-mm-dd'); put(pp,i,2,float(row.model),USD); put(pp,i,3,float(row.spy),USD); put(pp,i,4,float(row.deposits),USD0)
        put(pp,i,5,f'=B{i}-C{i}',NEG_USD); put(pp,i,6,f'=B{i}/D{i}-1',PCT); put(pp,i,7,f'=C{i}/D{i}-1',PCT)
        put(pp,i,8,float(row.tqqq),PCT); put(pp,i,9,float(row.cash),PCT)
    n=4+len(P); rules(pp,5,n,1,9)
    if len(P)>=2:
        lc=LineChart(); lc.title='Model vs SPY (same deposits)'; lc.add_data(Reference(pp,min_col=2,max_col=4,min_row=4,max_row=n),titles_from_data=True)
        lc.set_categories(Reference(pp,min_col=1,min_row=5,max_row=n)); lc.y_axis.numFmt=USD0; chart_fix(lc); lc.width=22; lc.height=10; pp.add_chart(lc,'K4')
    widths(pp,[12,15,18,16,18,16,16,12,12]); pp.freeze_panes='A5'

    # ================================================================ My Account (rows 6+ read back by pipeline)
    ma=wb['My Account']; ma.sheet_view.showGridLines=False
    sheet_title(ma,'My Account: real account log (optional)','Type your balance at each month end in the yellow cells (change a deposit in blue if it differs); entries are kept when the file auto-updates. The SPY close fills in automatically. The first row is the Dec 2026 start.',9)
    head(ma,5,['Month end','Deposit ($)','My account value ($)','SPY close ($, auto)','Total deposited ($)','My gain ($)','SPY same deposits ($)','Ahead of SPY ($)','Beating SPY?'],h=30)
    spy=E['SPY'].dropna(); log=inputs.get('log',{})
    for i,d in enumerate(pd.date_range('2026-12-31',periods=61,freq='ME')):
        r=6+i; put(ma,r,1,d.to_pydatetime(),'mmm yyyy')
        prev_logged=log.get(d.date().isoformat())
        dep=500 if i==0 else 150; put(ma,r,2,prev_logged[1] if prev_logged and isinstance(prev_logged[1],(int,float)) else dep,USD0,font=INPUT_FONT)   # editable, defaults filled
        as_input(ma.cell(r,3,prev_logged[0] if prev_logged else (500 if i==0 else None)),USD)
        sp=spy[spy.index<=d]; put(ma,r,4,float(sp.iloc[-1]) if (len(sp) and d<=spy.index[-1]+pd.offsets.MonthEnd(0)) else None,USD)
        put(ma,r,5,f'=B{r}' if i==0 else f'=E{r-1}+B{r}',USD0)
        put(ma,r,6,f'=IF(C{r}<>"",C{r}-E{r},"")',NEG_USD)
        put(ma,r,7,f'=B{r}' if i==0 else f'=IF(AND(D{r}<>"",D{r-1}<>"",G{r-1}<>""),G{r-1}*D{r}/D{r-1}+B{r},"")',USD)
        put(ma,r,8,f'=IF(AND(C{r}<>"",G{r}<>""),C{r}-G{r},"")',NEG_USD)
        put(ma,r,9,f'=IF(H{r}="","",IF(H{r}>=0,"YES","no"))',align='center')
    rules(ma,6,66,1,9); verdict_fmt(ma,'I6:I66',good='YES',mid=None,bad='no')
    widths(ma,[11,11,18,16,16,13,18,15,12]); ma.freeze_panes='A6'

    # ================================================================ Ticker Lab (+ test queue)
    lb=wb['Ticker Lab']; hd=wb.create_sheet('LiveData'); hd.sheet_state='hidden'
    lb.sheet_view.showGridLines=False
    sheet_title(lb,'Ticker Lab: plug in any ticker','Type up to 5 tickers in the yellow cells. INSTANT rows are live from Excel the moment you type (needs Microsoft 365 Excel, signed in and online). OVERNIGHT rows are the full model test from the daily 3:17 PM Pacific run; tickers typed here are scored at the next run.',7,sub_h=40)
    head(lb,5,['Test','Ticker 1','Ticker 2','Ticker 3','Ticker 4','Ticker 5','How to read it'])
    put(lb,6,1,'TYPE TICKER HERE',font=fnt(bold=True,color='C00000'))
    defaults=['NVDA','AAPL','INDA','AFK','JMIA']
    if inputs.get('lab'): defaults=(list(dict.fromkeys(inputs['lab']))+['']*5)[:5]
    INSTANT=[('price','Price now',"Last close from Excel's live feed",USD),
             ('d1','1-day change','',SIGNED),
             ('y1','1-year return','Past 12 months','+0%;-0%'),
             ('mom','12-1 momentum','12 months excluding the latest month; the core momentum signal','+0%;-0%'),
             ('hi','% of 52-week high','Near 100% = trading near its high (positive signal)',PCT0),
             ('sma','200-day average','',USD),
             ('above','Above 200-day?','YES = uptrend; the model only buys in uptrends',None),
             ('trend','Trend score (0-1)','Share of 50/100/200-day averages the price is above',DEC2),
             ('vol','Annual volatility','Above 60% = very bumpy',PCT0),
             ('dd','Max drawdown, 1 year','Worst fall from a peak in the past year',PCT0),
             ('sh','Sharpe, 1 year','Above 1 = strong risk-adjusted return',DEC2),
             ('verdict','INSTANT VERDICT','BUY ZONE = strong uptrend + positive momentum + volatility under 80%. WATCH = partial trend. AVOID = downtrend',None)]
    OVERNIGHT=[('verdict','MODEL VERDICT','PASS / WATCH / FAIL from the full model (ML + trend + risk + liquidity)',None),
               ('score','Model score (0-100)','Weighted score; 65+ with uptrend = PASS','0.0'),
               ('ml_pct','ML rank','Percentile in the ML ranking (100% = best)',PCT0),
               ('beta','Beta vs market','Move per 1% market move',DEC2),
               ('sharpe_3y','Sharpe, 3 years','Return per unit of risk over 3 years',DEC2),
               ('maxdd_3y','Max drawdown, 3 years','Worst fall from a peak over 3 years',PCT0),
               ('bh_cagr','Buy-hold CAGR, full history','Same stock just held',PCT),
               ('trend_cagr','200-day rule CAGR, full history','Same stock traded with the 200-day rule',PCT),
               ('bh_maxdd','Buy-hold max drawdown','',PCT0),
               ('trend_maxdd','200-day rule max drawdown','Usually much smaller than buy-hold: the point of the rule',PCT0),
               ('dollar_vol_m','$ volume/day ($M)','Under $5M/day fails the liquidity test','#,##0.0'),
               ('in_universe','In ML universe?','yes = among the 1,000 most-traded US stocks the ML model ranks',None)]
    r=7; section(lb,r,'INSTANT  (live, Microsoft 365 Excel)',1,7); r+=1; IR={}
    for key,lab_,note,_ in INSTANT: IR[key]=r; put(lb,r,1,lab_,font=BOLD if key=='verdict' else None); put(lb,r,7,note,font=NOTE); r+=1
    r+=1; section(lb,r,'OVERNIGHT  (full model test from the daily run)',1,7); r+=1; OR={}
    for key,lab_,note,_ in OVERNIGHT: OR[key]=r; put(lb,r,1,lab_,font=BOLD if key=='verdict' else None); put(lb,r,7,note,font=NOTE); r+=1
    assert r<QUEUE_FIRST_ROW-2, 'Ticker Lab rows overlap the test queue'
    N=320
    for k in range(5):
        col=CL(2+k); c=lb.cell(6,2+k,defaults[k] or None); as_input(c); c.font=fnt(bold=True,size=13,color='0000FF'); c.alignment=Alignment(horizontal='center')
        hc,rc,mc,dc=(CL(1+k*4+j) for j in range(4))   # LiveData: close, daily return, running max, drawdown
        hd[f'{hc}1']=ArrayFormula(f'{hc}1:{hc}{N}',f"=_xlfn.STOCKHISTORY('Ticker Lab'!{col}$6,TODAY()-460,TODAY(),0,0,1)")
        for i in range(1,N+1):
            if i>1: hd[f'{rc}{i}']=f'=IFERROR({hc}{i}/{hc}{i-1}-1,"")'
            hd[f'{mc}{i}']=f'=IFERROR(AGGREGATE(4,6,${hc}$1:{hc}{i}),"")'
            hd[f'{dc}{i}']=f'=IFERROR({hc}{i}/{mc}{i}-1,"")'
        cnt=f'COUNT(LiveData!{hc}1:{hc}{N})'
        idx=lambda back: f'INDEX(LiveData!{hc}1:{hc}{N},{cnt}-{back})'
        rng=lambda n,cc=hc: f'INDEX(LiveData!{cc}1:{cc}{N},{cnt}-{n-1}):INDEX(LiveData!{cc}1:{cc}{N},{cnt})'
        L_=lambda f: f'=IF({col}$6="","",IFERROR({f},"needs Excel 365"))'
        live={'price':L_(idx(0)),'d1':L_(f'{idx(0)}/{idx(1)}-1'),'y1':L_(f'{idx(0)}/{idx(251)}-1'),'mom':L_(f'{idx(21)}/{idx(251)}-1'),
              'hi':L_(f'{idx(0)}/MAX({rng(252)})'),'sma':L_(f'AVERAGE({rng(200)})'),'above':L_(f'IF({idx(0)}>AVERAGE({rng(200)}),"YES","no")'),
              'trend':L_(f'(({idx(0)}>AVERAGE({rng(50)}))+({idx(0)}>AVERAGE({rng(100)}))+({idx(0)}>AVERAGE({rng(200)})))/3'),
              'vol':L_(f'STDEV({rng(63,rc)})*SQRT(252)'),'dd':L_(f'AGGREGATE(5,6,{rng(252,dc)})'),
              'sh':L_(f'AVERAGE({rng(252,rc)})/STDEV({rng(252,rc)})*SQRT(252)')}
        T,M,V=(f'{col}{IR[x]}' for x in ('trend','mom','vol'))
        live['verdict']=f'=IF({col}$6="","",IF(AND(ISNUMBER({T}),ISNUMBER({M}),ISNUMBER({V})),IF(AND({T}>=0.67,{M}>0,{V}<0.8),"BUY ZONE",IF(AND({T}>=0.34,{M}>0),"WATCH","AVOID")),"needs Excel 365"))'
        for key,_,_,fm in INSTANT: put(lb,IR[key],2+k,live[key],fm,align='center')
        for key,_,_,fm in OVERNIGHT:
            LK=sc_lookup(key,f'{col}$6')
            f_=(f'=IF({col}$6="","",IFERROR({LK},"not scored yet"))' if key=='verdict'
                else f'=IF({col}$6="","",IFERROR(IF({LK}="","n/a",{LK}),"-"))')
            put(lb,OR[key],2+k,f_,fm,align='center')
        lb.cell(IR['verdict'],2+k).font=fnt(bold=True,size=12); lb.cell(OR['verdict'],2+k).font=fnt(bold=True,size=12)
    rules(lb,IR['price'],IR['verdict'],1,7); rules(lb,OR['verdict'],OR['in_universe'],1,7)
    verdict_fmt(lb,f'B{IR["verdict"]}:F{IR["verdict"]}',good='BUY ZONE',mid='WATCH',bad='AVOID')
    verdict_fmt(lb,f'B{OR["verdict"]}:F{OR["verdict"]}')
    verdict_fmt(lb,f'B{IR["above"]}:F{IR["above"]}',good='YES',mid=None,bad='no')
    bc=BarChart(); bc.title='Buy-hold vs 200-day rule (CAGR, full history)'
    bc.add_data(Reference(lb,min_col=1,max_col=6,min_row=OR['bh_cagr'],max_row=OR['trend_cagr']),from_rows=True,titles_from_data=True)
    bc.set_categories(Reference(lb,min_col=2,max_col=6,min_row=6,max_row=6)); bc.y_axis.numFmt=PCT0; chart_fix(bc); bc.width=16; bc.height=8; lb.add_chart(bc,'I5')
    # test queue (read back by pipeline.load_inputs)
    section(lb,QUEUE_FIRST_ROW-2,'TEST QUEUE  (type more tickers; the next daily run downloads and scores them)',1,7)
    head(lb,QUEUE_FIRST_ROW-1,['Ticker','Verdict','Score','Price ($)','1-yr return','200-day rule CAGR'])
    for i,t in enumerate(((inputs.get('tester') or [])+['']*QUEUE_LEN)[:QUEUE_LEN]):
        r=QUEUE_FIRST_ROW+i; as_input(lb.cell(r,1,t or None))
        put(lb,r,2,f'=IF(A{r}="","",IFERROR({sc_lookup("verdict",f"A{r}")},"pending"))',align='center')
        for j,(fld,fm) in enumerate((('score','0.0'),('price',USD),('ret_1y',PCT0),('trend_cagr',PCT)),3):
            LK=sc_lookup(fld,f'A{r}'); put(lb,r,j,f'=IF(A{r}="","",IFERROR(IF({LK}="","",{LK}),""))',fm,align='center')
    qend=QUEUE_FIRST_ROW+QUEUE_LEN-1; rules(lb,QUEUE_FIRST_ROW,qend,1,6); verdict_fmt(lb,f'B{QUEUE_FIRST_ROW}:B{qend}')
    put(lb,qend+2,1,'If you see "needs Excel 365": instant rows only work in Microsoft 365 Excel (desktop or web), signed in and online. Google Sheets and older Excel show the overnight rows only.',font=NOTE)
    widths(lb,[34,16,16,16,16,16,62]); lb.freeze_panes='B7'

    # ================================================================ Top Picks
    tp=wb['Top Picks']; tp.sheet_view.showGridLines=False
    sheet_title(tp,f'Top Picks: machine-learning stock ranking, top 50 (as of {asof})','LightGBM model on 15 signals, retrained each January on all prior data. The backtest holds 50 (inverse-vol weights); small accounts buy the top 10 (highlighted).',9)
    head(tp,4,['Rank','Ticker','ML score','Weight (top 50)','Buy in small account?','12-1 momentum','% of 52-wk high','Annual vol','Lottery flag'],h=30)
    for i,t in enumerate(sig['top50'],1):
        r=4+i; put(tp,r,1,i); put(tp,r,2,t,font=BOLD); put(tp,r,3,float(ml[t]),'0.0000'); put(tp,r,4,float(sig['top50_w'][t]),PCT)
        put(tp,r,5,'YES' if i<=10 else '',align='center'); put(tp,r,6,float(np.expm1(F.at[t,'mom'])),PCT0); put(tp,r,7,float(F.at[t,'hi52']),PCT0)
        put(tp,r,8,float(F.at[t,'vol']*np.sqrt(252)),PCT0); put(tp,r,9,'yes' if F.at[t,'maxret']>0.10 else '',align='center')
        if i<=10:
            for c in range(1,10): tp.cell(r,c).fill=HILITE
    rules(tp,5,4+len(sig['top50']),1,9)
    bc=BarChart(); bc.type='bar'; bc.title='Top 20 ML scores'; bc.add_data(Reference(tp,min_col=3,min_row=4,max_row=24),titles_from_data=True)
    bc.set_categories(Reference(tp,min_col=2,min_row=5,max_row=24)); bc.x_axis.scaling.orientation='maxMin'
    chart_fix(bc); bc.width=14; bc.height=12; bc.legend=None; tp.add_chart(bc,'K4')
    widths(tp,[6,9,10,14,14,13,13,11,10]); tp.freeze_panes='C5'

    # ================================================================ Global & EM
    gl=wb['Global & EM']; gl.sheet_view.showGridLines=False
    sheet_title(gl,'Global & EM: momentum across Africa, Asia, Latin America, Europe','Score = average of 3, 6 and 12-month returns. Hold the top 5 that beat T-bills, equal weight (highlighted); the rest goes to T-bills. Rebalanced monthly.',13)
    head(gl,4,['ETF','Region','Momentum score','Held?'])
    for i,(t,v) in enumerate(sorted(sig['global_scores'].items(),key=lambda kv:-kv[1]),5):
        held=t in sig['global_picks']
        put(gl,i,1,t,font=BOLD); put(gl,i,2,REGION.get(t,'')); put(gl,i,3,float(v),PCT); put(gl,i,4,'YES' if held else '',align='center')
        if held:
            for c in (1,2,4): gl.cell(i,c).fill=HILITE
    ng=4+len(sig['global_scores']); rules(gl,5,ng,1,4)
    gl.conditional_formatting.add(f'C5:C{ng}',ColorScaleRule(start_type='min',start_color='F8696B',mid_type='num',mid_value=0,mid_color='FFFFFF',end_type='max',end_color='63BE7B'))
    bc=BarChart(); bc.type='bar'; bc.title='Momentum by market'; bc.add_data(Reference(gl,min_col=3,min_row=4,max_row=ng),titles_from_data=True)
    bc.set_categories(Reference(gl,min_col=2,min_row=5,max_row=ng)); bc.y_axis.numFmt=PCT0; bc.x_axis.scaling.orientation='maxMin'; bc.x_axis.tickLblPos='low'
    chart_fix(bc); bc.legend=None; bc.width=16; bc.height=13; gl.add_chart(bc,'F4')
    widths(gl,[8,18,15,8]); gl.freeze_panes='A5'

    # ================================================================ Future Investments
    fi=wb['Future Investments']; fi.sheet_view.showGridLines=False
    sheet_title(fi,'Future Investments: scouting watchlist run through the model','Fed by the scouting thread (IPOs, spin-offs, Africa / EM). New listings need 12 months of prices before the model can fully rank them.',10)
    head(fi,4,['Ticker','What it is','Next catalyst','Verdict','Score','Days of history','1-yr return','Annual vol','Above 200-day','Model note'],h=30)
    for i,t in enumerate(WATCHLIST,5):
        what,cat=WATCH_NOTES.get(t,('',''))
        put(fi,i,1,t,font=BOLD); put(fi,i,2,what); put(fi,i,3,cat)
        for j,fld,fm in [(4,'verdict',None),(5,'score','0.0'),(6,'days','#,##0'),(7,'ret_1y',PCT0),(8,'ann_vol',PCT0),(9,'above_200d',None)]:
            LK=sc_lookup(fld,f'$A{i}'); put(fi,i,j,f'=IFERROR(IF({LK}="","",{LK}),"not listed yet")',fm,align='center')
        put(fi,i,10,f'=IF(D{i}="not listed yet","Starts trading later; tracked automatically once listed",IF(LEFT(D{i},3)="TOO","Under 1 year of data: trend and risk tests only after 252 days","Fully tested"))')
        for c in (2,3,10): fi.cell(i,c).alignment=Alignment(wrap_text=True,vertical='top')
        fi.row_dimensions[i].height=30
    rules(fi,5,4+len(WATCHLIST),1,10); verdict_fmt(fi,f'D5:D{4+len(WATCHLIST)}')
    widths(fi,[9,34,40,15,8,10,10,10,10,48]); fi.freeze_panes='B5'

    # ================================================================ Scorecard
    sc=wb['Scorecard']
    sheet_title(sc,f'Scorecard: every ticker run through the model tests (as of {asof})','Score = 40 ML rank + 20 trend + 15 Sharpe + 15 drawdown + 10 liquidity, minus 5 for lottery-like spikes. PASS = score 65+, above 200-day, $5M+ daily volume. Use the filter arrows to sort or search.',len(SC_COLS),sub_h=22)
    j=2   # group header row 3 (column A keeps the Dashboard link)
    while j<=len(SC_COLS):
        g=SC_COLS[j-1][3]; k=j
        while k<len(SC_COLS) and SC_COLS[k][3]==g: k+=1
        sc.merge_cells(start_row=3,start_column=j,end_row=3,end_column=k); x=sc.cell(3,j,g)
        x.font=fnt(bold=True,color=DARK,size=9); x.alignment=Alignment(horizontal='center')
        for c in range(j,k+1): sc.cell(3,c).fill=solid(LIGHT); sc.cell(3,c).border=Border(left=Side(style='thin',color='FFFFFF'))
        j=k+1
    head(sc,4,[h for _,h,_,_ in SC_COLS],h=42)
    for i,row in enumerate(S2.reindex(columns=[f for f,_,_,_ in SC_COLS]).itertuples(index=False),SC_FIRST):
        for j,(v,(_,_,fm,_)) in enumerate(zip(row,SC_COLS),1):
            if isinstance(v,(np.bool_,bool)): v='yes' if v else 'no'
            put(sc,i,j,v,fm)
    sc.auto_filter.ref=f'A4:{CL(len(SC_COLS))}{sc_last}'; sc.freeze_panes='B5'; verdict_fmt(sc,f'B5:B{sc_last}')
    sc.conditional_formatting.add(f'C5:C{sc_last}',ColorScaleRule(start_type='num',start_value=30,start_color='F8696B',mid_type='num',mid_value=55,mid_color='FFEB84',end_type='num',end_value=80,end_color='63BE7B'))
    widths(sc,[9,13,10,10,9,9,10,10,9,9,9,9,7,9,10,10,12,12,11,11,11,10,10])

    # ================================================================ Backtest
    bt=wb['Backtest']; bt.sheet_view.showGridLines=False
    sheet_title(bt,'Backtest: Jan 2007 to Nov 2026 (monthly, after costs, no lookahead)',f"Designed on 2007-2014; judged on 2015-2026. {R['N']} variants tried in total; the deflated Sharpe row adjusts for that. Every formula is explained on Metrics & Equations.",ns+2)
    head(bt,4,['Measure']+strategies,h=42)
    def block(r0,title_,D,rowsfmt):
        section(bt,r0,title_,1,1+ns)
        for i,(k,f) in enumerate(rowsfmt,r0+1):
            put(bt,i,1,k)
            for j,cn in enumerate(strategies,2): put(bt,i,j,float(D.at[cn,k]) if k in D.columns and pd.notna(D.at[cn,k]) else None,f)
        rules(bt,r0+1,r0+len(rowsfmt),1,1+ns)
        return r0+1+len(rowsfmt)
    r=block(5,'Full period',R['ST'],[('CAGR',PCT),('Volatility',PCT),('Sharpe',DEC2),('Max drawdown',PCT),('Deflated Sharpe (prob. real)',PCT0),('% years beat SPY',PCT0),('% years >= 30%',PCT0)])
    r=block(r+1,'Design period 2007-2014',R['IS'],[('CAGR',PCT),('Sharpe',DEC2),('Max drawdown',PCT)])
    r=block(r+1,'Out-of-sample 2015-2026',R['OOS'],[('CAGR',PCT),('Sharpe',DEC2),('Max drawdown',PCT),('Info ratio vs SPY',DEC2)])
    r+=2; section(bt,r,'Calendar-year returns',1,1+ns); r+=1; head(bt,r,['Year']+strategies,h=42); r+=1; y0=r
    for yv,row in R['yrs'].iterrows():
        put(bt,r,1,str(yv))
        for j,v in enumerate(row,2): put(bt,r,j,float(v),PCT)
        r+=1
    rules(bt,y0,r-1,1,1+ns)
    bt.conditional_formatting.add(f'B{y0}:{CL(1+ns)}{r-1}',ColorScaleRule(start_type='num',start_value=-0.5,start_color='F8696B',mid_type='num',mid_value=0,mid_color='FFFFFF',end_type='num',end_value=0.6,end_color='63BE7B'))
    bc=BarChart(); bc.type='col'; bc.title='Calendar-year returns'; bc.add_data(Reference(bt,min_col=2,max_col=1+ns,min_row=y0-1,max_row=r-1),titles_from_data=True)
    bc.set_categories(Reference(bt,min_col=1,min_row=y0,max_row=r-1)); bc.y_axis.numFmt=PCT0; bc.x_axis.tickLblPos='low'; chart_fix(bc); bc.width=28; bc.height=11; bt.add_chart(bc,'I4')
    r+=1; section(bt,r,'Growth of $500 + $150/month, Dec 2016 to Nov 2026',1,2+ns); r+=1; head(bt,r,['Month']+strategies+['Deposited'],h=42); r+=1; g0=r
    for i,(d,row) in enumerate(R['G'].iterrows()):
        put(bt,r,1,d.to_pydatetime(),'mmm yyyy')
        for j,v in enumerate(row,2): put(bt,r,j,float(v),USD0)
        put(bt,r,2+ns,f'=500+150*{i}',USD0); r+=1
    def growth_chart(title_,w,h):
        lc=LineChart(); lc.title=title_; lc.add_data(Reference(bt,min_col=2,max_col=2+ns,min_row=g0-1,max_row=r-1),titles_from_data=True)
        lc.set_categories(Reference(bt,min_col=1,min_row=g0,max_row=r-1)); lc.y_axis.numFmt=USD0; lc.x_axis.number_format='yyyy'; chart_fix(lc); lc.width=w; lc.height=h; return lc
    bt.add_chart(growth_chart('Growth of $500 + $150/month',28,11),'I28')
    ws.add_chart(growth_chart('Backtest: $500 + $150/month over 10 years',17,9),'J22')
    r+=1; section(bt,r,'Drawdown from peak (monthly)',1,1+ns); r+=1; head(bt,r,['Month']+strategies,h=42); r+=1; d0=r
    eq=(1+R['R']).cumprod(); dd=eq/eq.cummax()-1
    for d,row in dd.iterrows():
        put(bt,r,1,d.to_pydatetime(),'mmm yyyy')
        for j,v in enumerate(row,2): put(bt,r,j,float(v),PCT0)
        r+=1
    lc=LineChart(); lc.title='Drawdown (how far below the last peak)'; lc.add_data(Reference(bt,min_col=2,max_col=1+ns,min_row=d0-1,max_row=r-1),titles_from_data=True)
    lc.set_categories(Reference(bt,min_col=1,min_row=d0,max_row=r-1)); lc.y_axis.numFmt=PCT0; lc.x_axis.number_format='yyyy'; lc.x_axis.tickLblPos='low'; chart_fix(lc); lc.width=28; lc.height=11; bt.add_chart(lc,'I52')
    widths(bt,[30]+[18]*ns+[14]); bt.freeze_panes='B5'

    # ================================================================ Metrics & Equations
    me=wb['Metrics & Equations']; me.sheet_view.showGridLines=False
    sheet_title(me,'Metrics & Equations: what each hedge fund formula tells us','Values are for the full Jan 2007 to Nov 2026 backtest of each strategy.',3+ns,sub_h=20)
    head(me,4,['Metric','Equation','What it tells us']+strategies,h=42)
    eqs=[('CAGR','(End/Start)^(1/years) - 1','Steady yearly growth; compare with the 30% goal.',PCT),
         ('Volatility','stdev(monthly) x sqrt(12)','How bumpy the ride is.',PCT),
         ('Sharpe','(mean - T-bill) / volatility','Return per unit of total risk. 1+ strong.',DEC2),
         ('Sortino','(mean - T-bill) / downside deviation','Only losses count as risk.',DEC2),
         ('Max drawdown','min(value / running peak - 1)','Worst fall you must sit through.',PCT),
         ('Calmar','CAGR / |max drawdown|','Return per unit of worst loss.',DEC2),
         ('Beta','cov(R, SPY) / var(SPY)','Move per 1% market move.',DEC2),
         ('CAPM alpha','R - rf = a + b(Rm - rf)','Return not explained by market exposure.',PCT),
         ('Info ratio vs SPY','mean(R - SPY) / stdev(R - SPY)','How reliably it beats SPY; 0.5+ very good.',DEC2),
         ('Monthly VaR 95%','-5th percentile monthly return','1 month in 20 loses at least this.',PCT),
         ('Monthly CVaR 95%','-mean of returns below VaR','Average loss in those bad months.',PCT),
         ('Full Kelly leverage','(mean - rf) / variance','Growth-maximizing leverage; use half or less.','0.0"x"'),
         ('FF6 alpha (ann.)','R - rf = a + b MKT + s SMB + h HML + r RMW + c CMA + m MOM','Return left after all known factors.',PCT),
         ('FF6 alpha t','alpha / standard error','Above 2 = statistically convincing.',DEC2),
         ('FF6 MOM','m in the six-factor equation','How much comes from momentum.',DEC2),
         ('Deflated Sharpe (prob. real)','Phi[(SR - E[max SR of N trials]) x sqrt(T-1) / sqrt(1 - skew SR + (kurt-1)/4 SR^2)]','Chance the Sharpe is real after trying many variants (Bailey & Lopez de Prado 2014).',PCT0),
         ('Months underwater (longest)','longest run below a prior peak','How long you might wait to recover.','0'),
         ('% years >= 30%','share of calendar years at 30%+','How often the 30% goal was hit.',PCT0)]
    for i,(k,eq_,ex,f) in enumerate(eqs,5):
        put(me,i,1,k,font=BOLD); put(me,i,2,eq_); put(me,i,3,ex)
        for j,cn in enumerate(strategies,4): put(me,i,j,float(R['ST'].at[cn,k]),f)
        for j in range(1,4): me.cell(i,j).alignment=Alignment(wrap_text=True,vertical='top')
        for j in range(4,4+ns): me.cell(i,j).alignment=Alignment(vertical='top')
    rules(me,5,4+len(eqs),1,3+ns)
    widths(me,[26,40,44]+[16]*ns); me.freeze_panes='B5'

    # ================================================================ How It Works
    hw=wb['How It Works']; hw.sheet_view.showGridLines=False
    sheet_title(hw,'How It Works: Quant Model v2 methodology','The parts come from published research; the assembly and testing are ours. Not financial advice.',2,sub_h=20)
    notes_=[('Portfolio','v2 Growth: 60% Nasdaq trend sleeve, 20% global / emerging-market momentum, 20% machine-learning stock picks.'),
     ('Nasdaq trend sleeve','Hold up to 3x Nasdaq-100 (TQQQ) only when QQQ is above its 200-day average. Exposure = min(3, 45% / forecast volatility) (volatility-managed, Moreira & Muir 2017). Checked weekly on Fridays. Otherwise T-bills (SGOV).'),
     ('Global / EM sleeve','21 ETFs (US, developed, emerging, Africa, India, Brazil, Vietnam, Indonesia, gold, bonds). Score = average 3/6/12-month return; hold the top 5 that beat T-bills (dual momentum, Antonacci 2014).'),
     ('ML stock sleeve','LightGBM ranks the 1,000 most-traded US stocks on 15 signals: momentum (Jegadeesh-Titman), 52-week high (George-Hwang), frog-in-the-pan smoothness (Da-Gurun-Warachka 2014), residual momentum (Blitz 2011), lottery/MAX (Bali 2011), skewness, idiosyncratic volatility, illiquidity (Amihud 2002), beta, trend distance and size. Retrained each January on prior data only (Gu-Kelly-Xiu 2020 approach). Held only when SPY is above its 200-day average.'),
     ('Rigor','Signals use data through the prior day; 0.10% cost per trade, 0.95%/yr fund fee on leveraged ETFs, borrowing cost on leverage; designed on 2007-2014, judged out-of-sample on 2015-2026; the deflated Sharpe adjusts for all variants tried.'),
     ('What is original','The combination of a volatility-managed leveraged trend core, an ML stock ranker using the newer anomaly signals, and an EM/Africa momentum sleeve, tracked by an automated scorecard that runs any ticker through the same tests.'),
     ('Known limits','Stock data is mostly survivors (firms that later failed are missing). The out-of-sample decade was unusually good for the Nasdaq. Leveraged ETFs can lose 20%+ in a day. Expect lower live results than the backtest.'),
     ('Daily automation','Each weekday after the close the pipeline downloads prices, recomputes signals and scores, extends the paper portfolio, and rebuilds this workbook. Your Dashboard balance, My Account entries and Ticker Lab tickers and queue are kept.')]
    section(hw,4,'Methodology',1,2); r=5
    for a,b in notes_:
        put(hw,r,1,a,font=BOLD); put(hw,r,2,b)
        for c in (1,2): hw.cell(r,c).alignment=Alignment(wrap_text=True,vertical='top')
        r+=1
    rules(hw,5,r-1,1,2)
    r+=1; section(hw,r,'Tab guide',1,2); r+=1; t0=r
    for name,grp,desc in TABS:
        link(hw.cell(r,1),name,name); put(hw,r,2,f'{grp.title()}  ·  {desc}'); r+=1
    rules(hw,t0,r-1,1,2)
    put(hw,r+1,1,'Colour key: yellow cell with blue text = you type it; everything else is filled by the model. Tab colours: blue = today, green = research, purple = methodology.',font=NOTE)
    widths(hw,[24,120])

    # ---------------------------------------------------------------- print setup
    for w in wb.worksheets:
        w.page_setup.orientation='landscape'; w.page_setup.fitToWidth=1; w.page_setup.fitToHeight=0; w.sheet_properties.pageSetUpPr.fitToPage=True
    wb.active=0
    tmp=XLSX+'.tmp.xlsx'; wb.save(tmp); os.replace(tmp,XLSX)
