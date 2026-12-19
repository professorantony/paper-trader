import glob, os, sys, pandas as pd, numpy as np
sys.path.insert(0,'robot'); from backtest import stats
P={os.path.basename(f)[:-4]:pd.read_csv(f,parse_dates=["time"]).set_index("time")["close"] for f in glob.glob("research/*.csv")}
C=pd.DataFrame(P); C=C[C.index>="2016-01-01"]
spy=pd.read_csv("data/SPY_1day.csv",parse_dates=["time"]); spy.index=spy.time.dt.tz_convert(None).dt.normalize(); spy=spy.close.reindex(C.index).ffill()
R=C.pct_change().fillna(0)
def run(N=3,look=63,skip=5,filt=True,reb=5,cost=0.0005):
    w=pd.Series(0.0,index=C.columns); eq=[1.0]; days=C.index
    for i in range(1,len(days)):
        eq.append(eq[-1]*(1+(w*R.iloc[i]).sum()))
        if i>=look+skip and i%reb==0:
            mom=C.iloc[i-skip]/C.iloc[i-skip-look]-1
            nw=pd.Series(0.0,index=C.columns)
            on = (not filt) or spy.iloc[i]>spy.iloc[max(0,i-200):i].mean()
            if on:
                top=mom.dropna().nlargest(N).index; nw[top]=1/N
            eq[-1]*=1-cost*(nw-w).abs().sum(); w=nw
    e=pd.Series(eq,index=days); st=stats(e.pct_change().fillna(0))
    yr=(e.groupby(e.index.year).last()/e.groupby(e.index.year).last().shift(1).fillna(1)-1)*100
    return st, yr.round(0).astype(int).to_dict()
for N in (3,5,10):
  for f in (True,False):
    st,yr=run(N=N,filt=f); print(N,"filter" if f else "nofilter",st); print("   ",yr)
