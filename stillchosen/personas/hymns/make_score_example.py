"""Hymn (from hymns.json) -> ACE Music ABC score."""
import sys, json
sys.path.insert(0,'.')
from stillchosen import hymn
h=hymn.by_id('it_is_well_with_my_soul'); V=h['voices']; T=-3  # Db -> Bb
NAMES=['C','_D','D','E','E','F','_G','G','_A','A','B','B']
def note(m):  # key of Bb: Bb Eb natural in signature
    pc=m%12; o=m//12-5
    n={0:'C',1:'^C',2:'D',3:'E',4:'=E',5:'F',6:'^F',7:'G',8:'_A',9:'A',10:'B',11:'=B'}[pc]
    if o>=1: n=n.replace(n[-1],n[-1].lower())+"'"*(o-1)
    elif o<0: n+=","*(-o)
    return n
R=['C','Db','D','Eb','E','F','Gb','G','Ab','A','Bb','B']
Q={'':(0,4,7),'m':(0,3,7),'7':(0,4,7,10),'m7':(0,3,7,10),'dim':(0,3,6)}
def chord(b):
    act=[(n[2]+T) for v in V.values() for n in v if n[0]<=b<n[0]+n[1]]
    if not act: return None
    pcs={a%12 for a in act}; bass=min(act)%12; best=None
    for r in range(12):
        for q,iv in Q.items():
            s={(r+i)%12 for i in iv}; sc=2*len(pcs&s)-3*len(pcs-s)-1.0*len(s-pcs)+(1 if r==bass else 0)
            if best is None or sc>best[0]: best=(sc,r,q)
    _,r,q=best; return R[r]+q+('' if r==bass else '/'+R[bass])
S=[(a,d,m+T) for a,d,m in V['soprano']]
def seg(a,b,oct=0,cut=None):
    """melody from beat a to b as (start,dur,midi,chord), beats relative to a"""
    out=[]
    for s,d,m in S:
        if a<=s<b:
            e=s+d
            if cut and e>cut: e=cut
            c=chord(s) if (s-1)%2==0 or d>=2 else None
            out.append((s-a,e-s,m+12*oct,c))
    return out
def shift(x,o): return [(s+o,d,m,c) for s,d,m,c in x]
OK=[16,12,8,6,4,3,2,1]
def bars(events,n):
    grid=[]; t=0; last=None
    ev=sorted(events)
    out=[[] for _ in range(n)]
    def put(sym,st,ln,tie,ch):
        first=True
        while ln>0:
            room=16-st%16; l=min(room,ln); l=next(o for o in OK if o<=l)
            out[st//16].append((f'"{ch}"' if ch and first and sym!='z' else '')+sym+(str(l) if l>1 else '')+('-' if tie and ln-l>0 else ''))
            st+=l; ln-=l; first=False
    for s,d,m,c in ev:
        s=round(s*4); d=round(d*4)
        assert s>=t,(s,t)
        if s>t: put('z',t,s-t,False,None)
        if c==last: c=None
        if c: last=c
        put(note(m),s,d,True,c); t=s+d
    if t<n*16: put('z',t,n*16-t,False,None)
    r=[]
    for b in out: r.append('Z' if len(b) and all(x.startswith('z') for x in b) else ' '.join(b))
    return r
def lines(b): return '\n'.join('|'.join(b[i:i+4])+'|' for i in range(0,len(b),4))
def verse(oct): return seg(1,57,oct)
def refr(oct,cut=None): return seg(57,85,oct,cut)

import re
def push(ev,every=True):
    """modern feel: notes on beat 3, and long notes on beat 1, arrive an eighth early"""
    ev=[list(e[:3])+[None] for e in sorted(ev)]
    for i,e in enumerate(ev):
        if i and ((e[0]%4==2) or (e[0]%4==0 and e[1]>=2)) and ev[i-1][1]>=1 and abs(ev[i-1][0]+ev[i-1][1]-e[0])<.01:
            ev[i-1][1]-=.5; e[0]-=.5; e[1]+=.5
    return [tuple(e) for e in ev]
def rechord(bs,cs):
    out=[]
    for b,c in zip(bs,cs):
        b=re.sub(r'"[^"]*"','',b); out.append(b if b=='Z' else f'"{c}"'+b)
    return out
F=68+T
VC=['Bb','Bb/D','Eb','Bb','Gm7','Eb','F','Eb','Eb','Cm7','F','Gm7','Fsus4','Bb']
RC=['Bb','F/A','Gm7','Eb','Eb','Fsus4','Bb']
def verse(o):
    e=seg(1,57,o); return [(a,d,(65+12*o if m==64+12*o else m),c) for a,d,m,c in e]
def ref(o,cut=83): return seg(57,85,o,cut)
def desc():
    B,C,D=70,72,74
    return [(0,6,B),(6,1,B),(7,1,C),(8,6,D),(14,1,B),(15,1,C),(16,2,D),(18,1,C),(19,1,B),(20,2,C),(22,1.5,C),(23.5,.5,D),(24,2,B)]
def br(P,at,o):
    r=[]
    for i,p in enumerate(P):
        for (x,d),m in zip([(0,.5),(.5,.5),(1,.5),(1.5,1),(2.5,1.5)],p): r.append((at+i*4+x,d,m+12*o,None))
    return r
P1=[[62,62,65,67,65],[65,65,67,70,67],[65,65,70,72,70],[69,69,72,70,69]]
P2=[[70,70,70,72,70],[70,70,72,74,70],[70,70,72,74,74],[72,72,74,72,72]]
bridge=br(P1,0,-1)+br(P1,16,-1)+br(P1,32,0)+br(P1,48,0)+br(P2,64,0)+br(P2,80,0)
bridge[-1]=(90+4,1,72,None); 
bridge=[e for e in bridge if e[0]<94]+[(94,1,F,None),(95,1,F,None)]
fix=bridge
BC=['Gm7','Eb','Bb','F']*6
p=lambda m,at:[(at,1,m,None)]
def tie(ev,n,cs): return rechord(bars(ev,n),cs)
def whole(parts):
    """lay sections end to end so pushed notes may cross into the bar before"""
    t=0; ev=[]; names=[]
    for n,e,b,cs in parts:
        ev+=[(x+t*4,d,m,None) for x,d,m,*_ in e]; names.append((n,b,cs)); t+=b
    ev=sorted(ev); ev=[(a[0],min(a[1],(ev[i+1][0] if i+1<len(ev) else 1e9)-a[0]),a[2],None) for i,a in enumerate(ev)]
    ev=push(ev); bs=bars(ev,t); i=0; out=[]
    for n,b,cs in names: out.append((n,rechord(bs[i:i+b],cs))); i+=b
    return out
it=lambda o,at:[(at,1,F+12*o,None),(at+1,1,F+12*o,None)]
secs=whole([('intro',p(F-12,15),4,['Bb']*4),
 ('verse',verse(-1),14,VC),('chorus',ref(-1)+p(F,27),7,RC),
 ('verse',verse(0),14,VC),('chorus',ref(0),7,RC),
 ('bridge',bridge,24,BC),
 ('chorus',ref(0)+[(26,1,70),(27,1,72)],7,RC),
 ('chorus',desc()+[(26,1,70),(27,1,72)],7,RC),
 ('chorus',desc()+[(26,1,F-12),(27,1,F-12)],7,RC),
 ('outro',seg(73,85,-1),4,RC[4:]+['Bb'])])
o=['X:1','T:It Is Well','M:4/4','L:1/16','Q:1/4=74','V: Vocal clef=treble name="Vocal Melody" snm="Vocal"','K:Bb']
tot=0
for n,v in secs:
    o+=[f'% {n}','V: Vocal',lines(v)]; tot+=len(v)
    for b in v:
        x=16 if b=='Z' else sum(int(re.sub(r'[^0-9]','',t) or 1) for t in re.sub(r'"[^"]*"','',b).split()); assert x==16,(n,b,x)
abc='\n'.join(o)+'\n'; open('itiswell2.abc','w').write(abc); print(tot,tot*4/74*60); print(abc); print(json.dumps(abc))
