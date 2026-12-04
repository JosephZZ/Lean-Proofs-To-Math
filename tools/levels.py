import sqlite3,json,collections
c=sqlite3.connect("file:runs/sk1/store.sqlite?mode=ro",uri=True,timeout=600)
rows=[(i,s,json.loads(r)) for i,s,r in c.execute("select id,status,record from units")]
t=collections.defaultdict(collections.Counter); imp=collections.defaultdict(collections.Counter)
for i,s,r in rows:
    if r.get("kind")=="section": continue
    lvl=i.count(".")+1
    g={"skeleton":"est","merged":"est","active":"pend","claimed_known":"cite","known_confirmed":"cite","withdrawn":"wd","deduped":"dd"}.get(s,s)
    t[lvl][g]+=1; imp[lvl][r.get("importance")]+=1
for l in sorted(t): print(l, dict(t[l]), "| importance:", dict(sorted(imp[l].items(), key=lambda x: str(x[0]))))
print("importance overall", collections.Counter(r.get("importance") for i,s,r in rows))
print("pending importance", collections.Counter(r.get("importance") for i,s,r in rows if s=="active"))
