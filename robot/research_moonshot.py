exec(open('robot/research_moonshot_base.py').read().split('for sym in ["TSLA","QQQ","NVDA"]')[0])
d=pd.read_csv("data/TSLA_1day.csv",parse_dates=["time"]).set_index("time").close
rv=np.log(d).diff().rolling(20).std()*sqrt(252)
wk=d.resample("W-FRI").last().dropna(); v=rv.resample("W-FRI").last().reindex(wk.index)
for otm in (1.02,1.05,1.10):
  m=[]
  for i in range(len(wk)-1):
    S,S1,vol=wk.iloc[i],wk.iloc[i+1],v.iloc[i]*1.1
    if vol>0: K=S*otm; m.append(max(S1-K,0)/(bs(S,K,5/252,vol)*1.10))
  m=np.array(m)
  for f in (0.1,0.2,0.3,0.5):
    res=[]
    for s in range(len(m)-52):
        w=50.0
        for x in m[s:s+52]:
            bet=w*f
            if bet<1: break
            w=w-bet+bet*x
        res.append(w)
    r=np.array(res)
    print(f"OTM {int((otm-1)*100)}% bet {int(f*100)}%: 100x+ {(r>=5000).mean()*100:.1f}% | 10x+ {(r>=500).mean()*100:.1f}% | lost 90%+ {(r<=5).mean()*100:.0f}% | median ${np.median(r):.2f}")
