import json,glob,os
infra=("CLI exited 1","could not be repaired as JSON","No conversation found")
key={"U0.4.5.2.2","U0.4.4.12.2.1.3","U0.4.1"}
for f in glob.glob("runs/sk1/units/*/state.json"):
    s=json.load(open(f)); u=f.split("/")[-2]
    if s.get("stage")!="paused": continue
    last=None
    for l in open(os.path.dirname(f)+"/events.jsonl"):
        if '"action": "pause"' in l: last=json.loads(l)
    why=(last or {}).get("summary","")
    if any(x in why for x in infra) or u in key:
        s["stage"]=s.get("resume_stage") or "split"; s["sessions"]={}
        if u in key: s["manual_resumes"]=s.get("manual_resumes",0)+1
        json.dump(s,open(f+".tmp","w"),ensure_ascii=False,indent=1); os.replace(f+".tmp",f); print("unpaused",u,s["stage"])
