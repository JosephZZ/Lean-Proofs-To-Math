import sqlite3,json,collections,os
c=sqlite3.connect("file:runs/sk1/store.sqlite?mode=ro",uri=True,timeout=600)
U={}; ch=collections.defaultdict(list)
for i,p,s,r in c.execute("select id,parent,status,record from units"):
    U[i]=(p,s,json.loads(r)); ch[p].append(i)
print("keys", list(U["U0"][2].keys())[:40])
print(collections.Counter(s for p,s,r in U.values()))
def st(r): return str(r.get("statement") or r.get("statement_en") or "")
for t in ["U0.2.6.3.3","U0.2.6.3.1","U0.3.1.3.4"]:
    p,s,r=U[t]; print(t,s,"kids",[(k,U[k][1]) for k in ch[t]]); print("  ",st(r)[:300]); print("  outline chars",len(str(r.get("proof_outline",""))), "parent",p, st(U[p][2])[:150])
def desc(u):
    out=[]
    for k in ch[u]: out.append(k); out+=desc(k)
    return out
rows=[]
done={"skeleton","known_confirmed","claimed_known"}
for u,(p,s,r) in U.items():
    if s!="skeleton": continue
    d=desc(u)
    if len(d)<3: continue
    cnt=collections.Counter(U[k][1] for k in d)
    closed=sum(v for k,v in cnt.items() if k in done)
    rows.append((closed/len(d),len(d),u,dict(cnt),st(r)[:200]))
rows.sort(key=lambda x:(-x[0],-x[1]))
for x in rows[:45]: print(round(x[0],2),x[1],x[2],x[3],"|",x[4])
