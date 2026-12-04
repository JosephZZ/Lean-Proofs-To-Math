import sqlite3,json,collections,subprocess,sys,os,concurrent.futures as cf
RUN="runs/sk1/store.sqlite"; OUT="runs_restructure"; os.makedirs(OUT,exist_ok=True)
c=sqlite3.connect(f"file:{RUN}?mode=ro",uri=True,timeout=600)
U={}; ch=collections.defaultdict(list)
for i,p,s,r in c.execute("select id,parent,status,record from units"):
    U[i]=dict(parent=p,status=s,rec=json.loads(r)); ch[p].append(i)
def key(u): return [int(x) if x.isdigit() else x for x in u.replace("U","").split(".") if x]
for k in ch: ch[k].sort(key=key)
def desc(u):
    out=[]
    for k in ch[u]: out.append(k); out+=desc(k)
    return out
def depth(u): return u.count(".")
def one(u): return str(U[u]["rec"].get("statement",""))[:300]
def line(u,base):
    d=desc(u); cnt=collections.Counter(U[k]["status"] for k in d)
    return f'{"  "*(depth(u)-depth(base))}{u} [{U[u]["status"]}; {len(ch[u])} children; {len(d)} descendants {dict(cnt)}] {one(u)}'
prompt_rules=open(os.path.join(os.path.dirname(__file__),"restructure_prompt.md")).read()
def payload(t,maxd=3):
    r=U[t]["rec"]
    sub=[line(k,t) for k in desc(t) if depth(k)-depth(t)<=maxd]
    anc=[];p=U[t]["parent"]
    while p: anc.append(f'{p}: {one(p)}'); p=U[p]["parent"]
    others=[f'{k}: {one(k)}' for k in U if depth(k)<=3 and not k.startswith(t+".") and k!=t]
    return "\n".join([prompt_rules,"\n## TARGET UNIT",t,"Statement: "+one(t),
        "Precise statement: "+str(r.get("precise_statement",""))[:1500],
        "Core idea: "+str(r.get("core_idea_prerule") or r.get("core_idea",""))[:2500],
        "\n## ANCESTORS",*anc,"\n## SUBTREE (indented; status; counts)",*sub,
        "\n## OTHER UNITS (depth<=3, for duplicate detection)",*others])
def run(t):
    p=payload(t); open(f"{OUT}/{t}.prompt.md","w").write(p)
    res=subprocess.run(["claude","-p","--model","claude-opus-5-5","--effort","high","--tools","","--output-format","json"],input=p,capture_output=True,text=True,timeout=3600)
    open(f"{OUT}/{t}.raw.json","w").write(res.stdout+"\n"+res.stderr[-2000:])
    return t,res.returncode
targets=sys.argv[1].split(",")
with cf.ThreadPoolExecutor(6) as ex:
    for t,rc in ex.map(run,targets): print(t,rc,flush=True)
