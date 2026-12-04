import sqlite3,json,collections,subprocess,os
c=sqlite3.connect("file:runs/sk1/store.sqlite?mode=ro",uri=True,timeout=600)
U={};ch=collections.defaultdict(list)
for i,p,s,r in c.execute("select id,parent,status,record from units"):
    U[i]=(p,s,json.loads(r)); ch[p].append(i)
try: sizes=json.load(open("runs/sk1/queue_sizes.json"))["sizes"]
except Exception: sizes={}
def key(u): return [(0,int(x),"") if x.isdigit() else (1,0,x) for x in u[1:].split(".") if x]
lines=[]
def walk(u,d):
    p,s,r=U[u]
    if s in ("withdrawn","merged","deduped"): return
    st=str(r.get("statement",""))[:220]
    sz=sizes.get(u,[0])[0]
    kind=r.get("kind","")
    lines.append(f'{"  "*d}{u} [{kind or s}; imp {r.get("importance")}; {len(ch[u])} ch; pend {sz}] {st}')
    for k in sorted(ch[u],key=key): walk(k,d+1)
walk("U0",0)
prompt=open("papers_prompt.md").read()+"\n\n## TREE\n"+"\n".join(lines)
open("runs_papers_prompt.md","w").write(prompt)
res=subprocess.run(["claude","-p","--model","claude-opus-5-5","--effort","high","--tools","","--output-format","json"],input=prompt,capture_output=True,text=True,timeout=5400)
open("runs_papers.json","w").write(res.stdout+"\n"+res.stderr[-2000:])
print("done",res.returncode,len(lines))
