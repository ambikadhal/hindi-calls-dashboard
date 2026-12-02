"""Daily update: python3 update.py
Reads every .xlsx in data/ (sheet 'Calls', de-duplicated on Call ID), recomputes the plan,
and writes index.html (field-team page, from field.html) and dashboard.html (team dashboard, from tpl.html). Codes only: no referrer names, no phone numbers."""
import pandas as pd, numpy as np, json, glob, os, sys
TARGETS={'CR':118800,'WB':25500,'OD':5700}  # scaled from 240000/51500/11500 so the three sum to TH
TH=150000; TEAM_BASE=240000; MILE=100000; MILE_DAY=15; PEAK_DAY=20; E=0.004  # TH = company Hindi target (MILE/TEAM_BASE only used if MILESTONE=True)
TNAME={'CR':'Craftzens','WB':'mDigital-ParisevaOne','OD':'mDigital-OD'}
TOPN={'CR':25,'WB':15,'OD':10}
SCOPE={'CR':['Telugu','Kannada','Marathi','Tamil','Punjabi','Gujarati','Malayalam'],'WB':['Bangla'],'OD':['Telugu']}
TELSPLIT={'CR':3917,'OD':1083}  # sums to the 5000 Telugu target
REGT={'Telugu':5000,'Bangla':3000,'Kannada':1500,'Marathi':1500,'Tamil':1500,'Punjabi':1500,'Gujarati':1500,'Malayalam':1500}  # company-wide regional language targets
REG=['Telugu','Bangla','Kannada','Marathi','Tamil','Punjabi','Gujarati','Malayalam']
HIN=['Hindi']  # Bhojpuri/Haryanvi are shown separately, not in the Hindi count
MILESTONE=False  # no interim milestone: one smooth plan to the target
STRICT=MILESTONE    # hit MILE by MILE_DAY EOD strictly
CR_START=6000   # Craftzens goal for the first plan day is never below this; every other team/company is raised by the same factor

files=sorted(glob.glob('data/*.xlsx'))
# a whole-month export is the source of truth: QC can delete calls, so older files must not add them back
_full=glob.glob('data/*_2026-11-01_to_2026-11-30*.xlsx')
if _full: files=[max(_full,key=os.path.getmtime)]
print('reading',files)
d=pd.concat([pd.read_excel(f,sheet_name='Calls') for f in files],ignore_index=True).drop_duplicates('Call ID')
dt=pd.to_datetime(d['Call date (IST)'],format='%d %b %Y, %I:%M %p')
d['date']=dt.dt.normalize(); d['hour']=dt.dt.hour
UPTO=pd.Timestamp('2026-11-28')  # last day shown
d=d[d.date<=UPTO].copy()
d['code']=d['Referral code'].astype(str).str.upper().str.replace(r'^[^A-Z0-9]+','',regex=True)
# tidy typos: trailing punctuation, and spaced codes like 'CRIT 32' -> 'CRIT32' when that is a code seen cleanly elsewhere
d['code']=d.code.str.replace(r'[^A-Z0-9]+$','',regex=True)
_ok=set(d.code[d.code.str.fullmatch(r'[A-Z0-9]{2,10}')])
_sq=d.code.str.replace(r'[^A-Z0-9]','',regex=True)
d['code']=d.code.where(d.code.str.fullmatch(r'[A-Z0-9]{2,10}')|~_sq.isin(_ok),_sq)
def team(c):
    if c.startswith(('CR','JSSK','SB')): return 'CR'
    if c.startswith('OD'): return 'OD'
    if c.startswith('WB'): return 'WB'
    return 'UN'
d['team']=d.code.map(team); d['hin']=d.Language.isin(HIN)
days=pd.date_range(d.date.min(),d.date.max()); ND=len(days); LAST=days[-1].day; REM=30-LAST; first=LAST+1
lab=[x.strftime('%a %-d %b') for x in days]
print(len(d),'calls',lab[0],'to',lab[-1],'REM',REM)

def plan(s0,rem,gap=0):
    """daily goals first..30.
    Strict mode (before MILE_DAY, milestone not yet met): days first..MILE_DAY are sized so the milestone is hit exactly on MILE_DAY EOD
    (gently rising), then the rest is spread almost flat (+E/day). Otherwise: rise linearly from s0 to a peak on PEAK_DAY, then almost flat."""
    ds=list(range(first,31))
    if rem<=0: return [0]*len(ds),0
    if STRICT and gap>0 and first<=MILE_DAY:
        k=MILE_DAY-first+1; w=[1+0.1*i for i in range(k)]; base=gap/sum(w); g=[base*x for x in w]
        n=30-MILE_DAY
        if n>0:
            wp=[1+E*i for i in range(n)]; b=(rem-gap)/sum(wp); g+=[b*x for x in wp]
        return g,max(g)
    c0=[];cp=[]
    for x in ds:
        if first<PEAK_DAY and x<=PEAK_DAY: t=(x-first)/(PEAK_DAY-first); c0.append(s0*(1-t)); cp.append(t)
        elif first<PEAK_DAY: c0.append(0); cp.append(1+E*(x-PEAK_DAY))
        else: c0.append(0); cp.append(1+E*(x-first))
    P=(rem-sum(c0))/sum(cp)
    if P<s0: g=[rem/len(ds)]*len(ds); P=rem/len(ds)    # already ahead of schedule: hold flat
    else: g=[a+b*P for a,b in zip(c0,cp)]
    return g,P
def series(hd,done,target,M=None):
    b7=float(hd[-7:].mean()); y=float(hd[-1]); s0=max(max(y,b7)*F,float(np.ceil(hd.max()*1.05))); rem=target-done
    M=target*MILE/TEAM_BASE if M is None else M; g,P=plan(s0,rem,M-done); cum=(done+np.cumsum(g)).tolist()
    x=np.arange(1,ND); sl,ic=np.polyfit(x,hd[1:],1)
    fit=np.maximum(ic+sl*np.arange(ND,30),0)
    cross=next((first+i for i,v in enumerate(cum) if v>=M),None)
    pace=None
    if b7>0:
        k=(M-done)/b7; pace=None if k>REM else first+int(np.ceil(max(k,1))) -1
    need15=(M-done)/(MILE_DAY-LAST) if LAST<MILE_DAY else None
    return dict(target=target,hindi=int(done),remaining=int(rem),req=rem/REM,b7=b7,yest=y,s0=s0,peak=P,uplift=g[0]/b7 if b7 else 0,
      goal=g,cum=cum,hd=hd.tolist(),cumact=np.cumsum(hd).tolist(),flat=float(done+REM*b7),trend=float(done+fit.sum()),
      trendpath=(done+np.cumsum(fit)).tolist(),flatpath=(done+np.cumsum([b7]*REM)).tolist(),
      mile=dict(target=float(M),gap=float(M-done),cross=cross,pace_cross=pace,need15=need15,done_pct=float(done/M)),
      ckpt={str(n):int(round(cum[n-first],-2)) for n in (15,20,25,30) if n>=first})
_c=d[(d.team=='CR')&d.hin].groupby('date').size().reindex(days,fill_value=0).values
F=max(1.0,CR_START/max(_c[-1],_c[-7:].mean()))
print('start factor',round(F,3))
hs=d[d.hin]; hsum=int(hs.groupby('date').size().reindex(days,fill_value=0).sum())
chd=hs.groupby('date').size().reindex(days,fill_value=0).values
out={'nomile':not MILESTONE,'days':lab,'dnum':[x.day for x in days],'LAST':LAST,'REM':REM,'milestone':MILE,'F':F,'mileDay':MILE_DAY,'peakDay':(MILE_DAY if (STRICT and LAST<MILE_DAY) else PEAK_DAY),'strict':bool(STRICT and LAST<MILE_DAY),
 'co':series(chd,hsum,TH,MILE)}
_ha=d.groupby(['date','hour']).size().unstack(fill_value=0).reindex(index=days,columns=range(24),fill_value=0)  # all calls, all languages
out['co'].update(heatAll=_ha.values.tolist(),hourAll=_ha.loc[days[1:]].mean().round(1).tolist(),calls=len(d),odia=int((d.Language=='Odia').sum()),eng=int((d.Language=='English').sum()),
 reg={l:int((d.Language==l).sum()) for l in REG},regt=REGT,
 oth={l:int(n) for l,n in d[~d.Language.isin(REG+['Hindi'])].Language.value_counts().items()},
 regl={l:d[d.Language==l].groupby('date').size().reindex(days,fill_value=0).tolist() for l in REG},
 alld=d.groupby('date').size().reindex(days,fill_value=0).tolist(),
 alll={l:d[d.Language==l].groupby('date').size().reindex(days,fill_value=0).tolist() for l in d.Language.dropna().unique()},
 regd=d[d.Language.isin(REG)].groupby('date').size().reindex(days,fill_value=0).tolist(),unassigned=int(hs[hs.team=='UN'].shape[0]))
out['teams']={}
for T in TARGETS:
    S=d[d.team==T]; H=S[S.hin]
    hd=H.groupby('date').size().reindex(days,fill_value=0).values
    r=series(hd,len(H),TARGETS[T]); r.update(name=TNAME[T],calls=len(S),topn=TOPN[T])
    ratio=r['goal'][0]/r['b7'] if r['b7'] else 0
    c=H.groupby(['code','date']).size().unstack(fill_value=0).reindex(columns=days,fill_value=0)
    ct=S.groupby('code').size(); tt=c.sum(axis=1).sort_values(ascending=False)
    r['ncodes']=int(S.code.nunique()); r['top5share']=float(tt.head(5).sum()/max(len(H),1))
    r['top']=[dict(code=k,hindi=int(tt[k]),total=int(ct[k]),daily=c.loc[k].tolist()) for k in tt.head(TOPN[T]).index]
    chg=c[days[-5:]].mean(axis=1)-c[days[:5]].mean(axis=1); big=tt[tt>=60].index; rs=chg[big].sort_values()
    mk=lambda k:dict(code=k,a=float(c.loc[k,days[:5]].mean()),b=float(c.loc[k,days[-5:]].mean()))
    r['fall']=[mk(k) for k in rs.head(6).index if rs[k]<0]; r['rise']=[mk(k) for k in rs.tail(6).index[::-1] if rs[k]>0]
    dm=c[(c[days[:-3]].sum(axis=1)>=15)&(c[days[-3:]].sum(axis=1)==0)]
    r['dormant']=[dict(code=k,calls=int(dm.loc[k].sum()),last=lab[int(np.nonzero(dm.loc[k].values)[0][-1])]) for k in dm.sum(axis=1).sort_values(ascending=False).index[:10]]
    LR=[]
    for l in sorted(set(SCOPE[T])|{x for x in REG if (S.Language==x).any()},key=lambda x:-int((S.Language==x).sum())):
        own=int((S.Language==l).sum()); comp=int((d.Language==l).sum())
        tg=TELSPLIT[T] if (l=='Telugu' and T in TELSPLIT) else REGT[l]; done=own  # this team's own calls only
        src=S
        dl=src[src.Language==l].groupby('date').size().reindex(days,fill_value=0).values.tolist()
        LR.append(dict(lang=l,target=tg,done=done,own=own,comp=comp,perday=max(tg-done,0)/REM,daily=dl))
    r['langs']=LR
    r['oth']={l:int(n) for l,n in S[~S.Language.isin(REG+['Hindi'])].Language.value_counts().items()}
    r['alld']=S.groupby('date').size().reindex(days,fill_value=0).tolist()
    r['alll']={l:S[S.Language==l].groupby('date').size().reindex(days,fill_value=0).tolist() for l in S.Language.dropna().unique()}
    r['regd']=S[S.Language.isin(REG)].groupby('date').size().reindex(days,fill_value=0).tolist()
    h=H.groupby(['date','hour']).size().unstack(fill_value=0).reindex(index=days,columns=range(24),fill_value=0)
    r['heat']=h.values.tolist(); r['hourAvg']=h.loc[days[1:]].mean().round(1).tolist()
    am=H.groupby('date')['Patient mobile'].nunique().reindex(days,fill_value=0).values
    r['actmob']=am.tolist(); r['cpm']=float(hd[-7:].sum()/max(am[-7:].sum(),1)); r['b7mob']=float(am[-7:].mean())
    r['need_mob']=float(r['goal'][-1]/max(r['cpm'],1))
    out['teams'][T]=r
# code-wise rows (codes only)
a=d[d.team!='UN']; c=a[a.hin].groupby(['code','date']).size().unstack(fill_value=0).reindex(index=sorted(a.code.unique()),columns=days,fill_value=0)  # every code, even with zero Hindi calls
tm=a.groupby('code').team.first(); al=a.groupby('code').size(); ay=a[a.date==days[-1]].groupby('code').size()
rg=a[a.Language.isin(REG)]; rgl=rg.groupby(['code','Language']).size(); rgd=rg.groupby(['code','date']).size().unstack(fill_value=0).reindex(index=c.index,columns=days,fill_value=0)
rgl_d={k:{l:int(n) for l,n in g.droplevel(0).items()} for k,g in rgl.groupby(level=0)}
out['codes']=[[k,tm[k],int(c.loc[k].sum()),int(al[k]),c.loc[k].tolist(),int(ay.get(k,0)),int(rgd.loc[k].sum()),rgl_d.get(k,{}),rgd.loc[k].tolist()] for k in c.index]
out['regTeam']={l:d[d.Language==l].groupby('team').size().to_dict() for l in REG}
# project complete: publish achieved counts only, no targets, goals or plan figures
PLANK=['target','goal','cum','remaining','req','peak','mile','ckpt','flat','trend','trendpath','flatpath','s0','uplift','need_mob']
for r in [out['co']]+list(out['teams'].values()):
    for k in PLANK: r.pop(k,None)
    for x in r.get('langs',[]): x.pop('target',None); x.pop('perday',None)
for k in ['milestone','mileDay','peakDay','F','strict','REM']: out.pop(k,None)
tpl=open('tpl.html').read()
open('dashboard.html','w').write(tpl.replace('/*DATA*/null',json.dumps(out,default=float)))
# ---- field-team page (index.html): one record per referral code, no names / phone numbers ----
v=d[d.code.str.fullmatch(r'[A-Z0-9]{2,10}')]
TN={'CR':'Craftzens','WB':'ParisevaOne','OD':'mDigital-OD','UN':''}
g=v.groupby('code'); allc=g.size().sort_values(ascending=False); rank={k:i+1 for i,k in enumerate(allc.index)}
dayall=v.groupby(['code','date']).size().unstack(fill_value=0).reindex(columns=days,fill_value=0)
dayhin=v[v.hin].groupby(['code','date']).size().unstack(fill_value=0).reindex(index=allc.index,columns=days,fill_value=0)
hr=v.groupby(['code','hour']).size().unstack(fill_value=0).reindex(columns=range(24),fill_value=0)
nq=v[v.Status!='Qualified'].groupby('code').size()
lg=v.groupby(['code','Language','date']).size().unstack(fill_value=0).reindex(columns=days,fill_value=0)
tmap=v.groupby('code').team.first()
F={}
for k in allc.index:
    L=lg.loc[k]; F[k]=dict(t=TN[tmap[k]],r=rank[k],n=int(allc[k]),nq=int(nq.get(k,0)),a=dayall.loc[k].tolist(),h=dayhin.loc[k].tolist(),hr=hr.loc[k].tolist(),
        l={l:L.loc[l].tolist() for l in L.index.get_level_values(0) if L.loc[l].sum()>0})
fo={'days':lab,'dnum':[x.day for x in days],'n':len(allc),'upto':lab[-1],'tot':int(len(v)),
    'q':[int(allc.iloc[min(int(len(allc)*p),len(allc)-1)]) for p in (0,.1,.25,.5)],'codes':F}
open('index.html','w').write(open('field.html').read().replace('/*DATA*/null',json.dumps(fo,default=float,separators=(',',':'))))
for T,r in out['teams'].items(): print(T,'Hindi',r['hindi'],'all calls',r['calls'])
print('CO Hindi',out['co']['hindi'],'all calls',out['co']['calls'])
