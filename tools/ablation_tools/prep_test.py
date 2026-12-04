import sys, json
sys.argv=['x']
import run_one as R
for v,run,u in [('notools','TR2','U0.3.3.3.1.3')]:
    d,ud,inp=R.prepare(v,run,u); s=json.load(open(ud/'state.json'))
    print(u, s['stage'], s['lean'], s['serial'], 'fid ok', s['fidelity_skeleton']['text']==inp.get('fidelity_skeleton'), 'paper ok', s['confirmed']['editor']['paper']==inp['paper'])
