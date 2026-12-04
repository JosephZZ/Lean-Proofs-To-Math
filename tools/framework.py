import sqlite3,json,subprocess
c=sqlite3.connect("file:runs/sk1/store.sqlite?mode=ro",uri=True,timeout=600)
U={i:(p,s,json.loads(r)) for i,p,s,r in c.execute("select id,parent,status,record from units")}
papers=json.load(open("papers.json"))
sizes=json.load(open("runs/sk1/queue_sizes.json"))["sizes"]
def info(u):
    if u not in U: return f"{u}: (missing)"
    p,s,r=U[u]
    return f"{u} [{s}] {r.get('statement','')}\n   core idea: {str(r.get('core_idea',''))[:900]}"
parts=[open("prompt_framework.md").read(),"\n## AUTHOR'S OWN OVERVIEW NOTE\n",open("../author_note.txt").read(),
 "\n## PROPOSED PAPER ORGANIZATION (from the current unit tree)\n",json.dumps({k:papers[k] for k in ("papers","dependency_story")},ensure_ascii=False),
 "\n## MAIN UNITS OF THE PAPERS (statement + core idea)\n"]
seen=set()
for pp in papers["papers"]:
    for u in [pp["main_unit"]]+[x for s in pp["sections"] for x in s["units"]]:
        if u not in seen: seen.add(u); parts.append(info(u))
big=sorted(((v[0],k) for k,v in sizes.items() if k in U and U[k][1]=="active"),reverse=True)[:40]
parts.append("\n## LARGEST NOT-YET-SPLIT UNITS (exclusive pending Lean lines)\n")
for n,u in big: parts.append(f"{n} lines — "+info(u))
paused=[u for u,(p,s,r) in U.items() if s=="active" and False]
prompt="\n".join(parts); open("runs_framework_prompt.md","w").write(prompt)
res=subprocess.run(["claude","-p","--model","claude-opus-5-5","--effort","high","--tools","","--output-format","json"],input=prompt,capture_output=True,text=True,timeout=5400)
open("runs_framework.json","w").write(res.stdout+"\n"+res.stderr[-2000:]); print("done",res.returncode,len(prompt))
