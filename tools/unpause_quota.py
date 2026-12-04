import json,glob,os
n=0;skip=0
for f in glob.glob("runs/sk1/units/*/state.json"):
    s=json.load(open(f))
    if s.get("stage")!="paused": continue
    ev=os.path.join(os.path.dirname(f),"events.jsonl")
    last=None
    for l in open(ev):
        if '"action": "pause"' in l: last=json.loads(l)
    if not last or "failed splitter calls" not in last.get("summary","") or not last["time"].startswith("2026-11-25T12:"):
        skip+=1; continue
    if "resume_stage" not in s: print("no resume_stage",f); continue
    s["stage"]=s["resume_stage"]; s["sessions"]={}
    tmp=f+".tmp"; json.dump(s,open(tmp,"w"),ensure_ascii=False,indent=1); os.replace(tmp,f); n+=1
print("unpaused",n,"left paused",skip)
