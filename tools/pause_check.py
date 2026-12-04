import json,glob,os
out=[]
for f in sorted(glob.glob("runs/sk1/units/*/state.json")):
    s=json.load(open(f))
    if s.get("stage")!="paused": continue
    u=f.split("/")[-2]; d=os.path.dirname(f)
    last=None
    for l in open(d+"/events.jsonl"):
        if '"action": "pause"' in l: last=json.loads(l)
    gaps=[]
    pf=sorted(glob.glob(d+"/call-*-prover-*.json"),key=os.path.getmtime)
    if pf:
        try:
            a=json.load(open(pf[-1]))["answer"]; gaps=[g for g in a.get("gaps",[]) if (isinstance(g,dict) and g.get("kind")=="structural") or (isinstance(g,str) and "结构" in g[:6])]
        except Exception as e: gaps=[str(e)]
    out.append(f"== {u} | {last and last['time'][:16]} | {last and last['summary']} | resumes={s.get('manual_resumes',0)}")
    for g in gaps[:3]: out.append("   - "+str(g.get('text') if isinstance(g,dict) else g)[:300])
print("\n".join(out))
