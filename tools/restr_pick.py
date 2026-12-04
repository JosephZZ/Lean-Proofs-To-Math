import sqlite3,json,collections,os
c=sqlite3.connect("file:runs/sk1/store.sqlite?mode=ro",uri=True,timeout=600)
U={};ch=collections.defaultdict(list)
for i,p,s in c.execute("select id,parent,status from units"): U[i]=s; ch[p].append(i)
done={f[:-9] for f in os.listdir("runs_restructure") if f.endswith(".raw.json")}
pick=[u for u,s in U.items() if s=="skeleton" and ch[u] and (1<=u.count(".")<=2 or len(ch[u])>8) and u not in done]
print(",".join(sorted(pick)))
