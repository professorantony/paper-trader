import pandas as pd, numpy as np
from math import log, sqrt, exp, erf
N=lambda x:0.5*(1+erf(x/sqrt(2)))
def bs(S,K,T,v): 
    d1=(log(S/K)+0.5*v*v*T)/(v*sqrt(T)); d2=d1-v*sqrt(T); return S*N(d1)-K*N(d2)
for sym in ["TSLA","QQQ","NVDA"]:
    d=pd.read_csv(f"data/{sym}_1day.csv",parse_dates=["time"]).set_index("time").close
    rv=np.log(d).diff().rolling(20).std()*sqrt(252)
    wk=d.resample("W-FRI").last().dropna(); v=rv.resample("W-FRI").last().reindex(wk.index)
    mult=[]  # wallet multiple each week (all-in 5% OTM 1-week call, cost +10% spread)
    for i in range(len(wk)-1):
        S,S1,vol=wk.iloc[i],wk.iloc[i+1],v.iloc[i]*1.1
        if not vol>0: mult.append(np.nan);continue
        K=S*1.05; c=bs(S,K,5/252,vol)*1.10
        mult.append(max(S1-K,0)/c)
    m=pd.Series(mult).dropna().values
    # 52-week runs starting each week; all-in each week; once ~0 it's dead (<$1 can't buy)
    res=[]
    for s in range(len(m)-52):
        w=50.0; 
        for x in m[s:s+52]:
            w*=x
            if w<1: w=0;break
        res.append(w)
    r=np.array(res)
    print(sym,"weekly win%",round((m>1).mean()*100,1),"| 1-year runs:",len(r),
          "wiped out %",round((r==0).mean()*100,1),"ended >$50 %",round((r>50).mean()*100,1),
          ">$1000 %",round((r>1000).mean()*100,2),">$1M %",round((r>=1e6).mean()*100,2),"best $",round(r.max()))
print("--- bet only a slice of the wallet each week ---")
for sym in ["TSLA","NVDA"]:
    d=pd.read_csv(f"data/{sym}_1day.csv",parse_dates=["time"]).set_index("time").close
    rv=np.log(d).diff().rolling(20).std()*sqrt(252)
    wk=d.resample("W-FRI").last().dropna(); v=rv.resample("W-FRI").last().reindex(wk.index)
    m=[]
    for i in range(len(wk)-1):
        S,S1,vol=wk.iloc[i],wk.iloc[i+1],v.iloc[i]*1.1
        if vol>0: K=S*1.05; m.append(max(S1-K,0)/(bs(S,K,5/252,vol)*1.10))
    m=np.array(m)
    for f in (0.1,0.25,0.5):
        res=[]
        for s in range(len(m)-52):
            w=50.0
            for x in m[s:s+52]:
                bet=w*f
                if bet<1: break
                w=w-bet+bet*x
            res.append(w)
        r=np.array(res)
        print(sym,f"bet {int(f*100)}%/wk: median $",round(np.median(r),2),"| ended under $5:",round((r<5).mean()*100),"% | doubled+:",round((r>=100).mean()*100),"% | 10x+ ($500):",round((r>=500).mean()*100,1),"% | $1M:",round((r>=1e6).mean()*100,2),"% | best $",round(r.max()))
