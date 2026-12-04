#!/usr/bin/env python3
"""Build reader cards for every live concept unit whose Lean round trip has passed.

Read-only on the method repo: it reads runs/<RUN>/store.sqlite (mode=ro), runs/<RUN>/units/<U>/state.json and
paper.md, and never writes there. Output goes to $RH_ROOT/rh-work/reader/.

Pipeline per unit (fresh `claude -p` session per call, no tools):
  1. write   : prompts/writer.md + the unit's paper.md + parent statement/core idea + children statements -> card
  2. lint    : deterministic checks (forbidden words / code identifiers, evidence quotes verbatim in paper,
               children_roles ids == tree children)
  3. check   : prompts/check.md, a second fresh Opus call verifies each field (supported/unsupported/wrong)
  4. revise  : once, if the check or the lint flagged anything (prompts/revise.md)
  5. recheck : a fresh check of the revised card (reported, no second revision)

Incremental: a unit is (re)built only if its card is missing or the sha256 of its paper.md changed
(or --force). Units not yet passed are listed as skipped; re-run the script after they pass.

Usage: build_cards.py [--dry-run] [--units U0.5 U0.3 ...] [--jobs 6] [--force] [--limit N] [--summary-only]
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO, RH_TMP, WORK  # machine paths: py/rhpaths.py
import argparse, concurrent.futures as cf, hashlib, json, os, re, sqlite3, subprocess, sys, threading, time

REPO = str(REPO)
RUNS = ['TR1', 'TR2', 'TR3']
TREE_RUN = 'TR3'                      # the run whose store holds the current unit tree
LIVE = {'skeleton', 'active', 'passed', 'lean_open'}
OUT = f'{WORK}/reader'
MODEL = 'claude-opus-5-5'
CWD = f'{RH_TMP}/reader_cwd'
FIELDS = ['title', 'one_sentence', 'new_concept', 'problem_solved', 'why_introduced', 'key_idea',
          'children_roles', 'known_results_used', 'difficulty_note', 'evidence']
KEYS = ['unit'] + FIELDS
INTERP = ['problem_solved', 'why_introduced']          # interpretive fields: grounded + true (check_interp.md)
FACTUAL = [f for f in FIELDS if f not in INTERP]       # factual fields: supported by the paper (check.md)
KIND = {'problem_solved': 'interpretation', 'why_introduced': 'interpretation'}
lock = threading.Lock()


def sha(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


def load_store(run):
    c = sqlite3.connect(f'file:{REPO}/runs/{run}/store.sqlite?mode=ro', uri=True)
    rows = c.execute('select id, parent, status, record from units').fetchall()
    c.close()
    return {r[0]: dict(parent=r[1], status=r[2], rec=json.loads(r[3])) for r in rows}


def unit_states(u):
    """All runs' state.json for unit u: list of (run, state, mtime, has_paper)."""
    out = []
    for r in RUNS:
        p = f'{REPO}/runs/{r}/units/{u}/state.json'
        if os.path.exists(p):
            try:
                s = json.load(open(p))
            except Exception:
                continue
            out.append((r, s, os.path.getmtime(p), os.path.exists(f'{REPO}/runs/{r}/units/{u}/paper.md')))
    return out


def discover():
    store = load_store(TREE_RUN)
    live = sorted(u for u, v in store.items() if v['status'] in LIVE)

    def eff_parent(u):
        p = store[u]['parent']
        while p is not None and store.get(p, {}).get('status') not in LIVE:
            nxt = store.get(p, {}).get('rec', {}).get('merged_into') or store.get(p, {}).get('parent')
            p = nxt
        return p

    units = {}
    for u in live:
        sts = unit_states(u)
        passed = [x for x in sts if x[1].get('outcome') == 'passed' and x[1].get('stage') == 'done' and x[3]]
        best = max(passed, key=lambda x: x[2]) if passed else None
        latest = max(sts, key=lambda x: x[2]) if sts else None
        units[u] = dict(id=u, parent=eff_parent(u), store=store[u], best=best, latest=latest,
                        runs=[(x[0], x[1].get('stage'), x[1].get('outcome')) for x in sts])
    for u in units.values():
        u['children'] = sorted((c for c in units if units[c]['parent'] == u['id']),
                               key=lambda c: [int(x) for x in c[1:].split('.')])
    return units


def stmt_of(units, u):
    """statement / precise_statement / core_idea of unit u: passed run's confirmed.editor, else latest state's
    confirmed.editor, else the store record."""
    x = units[u]
    for cand in (x['best'], x['latest']):
        if cand:
            ed = (cand[1].get('confirmed') or {}).get('editor') or {}
            if ed.get('statement'):
                return dict(statement=ed.get('statement'), precise_statement=ed.get('precise_statement'),
                            core_idea=ed.get('core_idea'))
    rec = x['store']['rec']
    return dict(statement=rec.get('statement'), precise_statement=rec.get('precise_statement'),
                core_idea=rec.get('core_idea'))


def paper_title(text):
    for line in text.splitlines():
        if line.startswith('#'):
            return line.lstrip('#').strip()
    return ''


def context(units, u):
    x = units[u]
    run = x['best'][0]
    ppath = f'{REPO}/runs/{run}/units/{u}/paper.md'
    paper = open(ppath).read()
    me = stmt_of(units, u)
    par = None
    if x['parent']:
        ps = stmt_of(units, x['parent'])
        par = dict(unit=x['parent'], statement=ps['statement'], core_idea=ps['core_idea'],
                   role_assigned_to_this_section=x['store']['rec'].get('parent_role'))
    kids = []
    for c in x['children']:
        cs = stmt_of(units, c)
        kids.append(dict(unit=c, statement=cs['statement'],
                         role_in_parent_plan=units[c]['store']['rec'].get('parent_role')))
    return dict(unit=u, run=run, paper_path=ppath, paper=paper, paper_sha256=sha(ppath), title=paper_title(paper),
                me=me, parent=par, children=kids)


def render_inputs(ctx):
    par = ctx['parent']
    s = [f"SECTION ID: {ctx['unit']}", f"SECTION TITLE (from the paper): {ctx['title']}", '',
         'THIS SECTION\'S STATEMENT (one sentence): ' + (ctx['me']['statement'] or ''),
         'THIS SECTION\'S CORE IDEA (author\'s summary): ' + (ctx['me']['core_idea'] or ''), '']
    if par:
        s += ['PARENT CONTEXT (the section that cites this one):', f"  parent id: {par['unit']}",
              f"  parent statement: {par['statement']}", f"  parent core idea: {par['core_idea']}",
              f"  role the parent's plan assigned to this section: {par['role_assigned_to_this_section']}", '']
        cit = ctx.get('citing')
        if cit is not None:
            if cit.get('passages'):
                s.append('PARENT CITING PASSAGE (where the parent paper uses this section\'s result'
                         + (f", cited as \"{cit['label']}\"" if cit.get('label') else '') + '):')
                for ps_ in cit['passages']:
                    s.append(f"  [{ps_['where']}] {ps_['text']}")
            else:
                s.append('PARENT CITING PASSAGE: not located (the parent paper does not cite this result explicitly,'
                         ' or it is cited only by description). Keep why_introduced conservative.')
            s.append('')
    else:
        s += ['PARENT CONTEXT: none — this is the root section (the main theorem).', '']
    if ctx['children']:
        s.append('SUBSECTIONS (their results are cited in the paper as proved theorems):')
        for k in ctx['children']:
            s.append(f"  - id {k['unit']}: {k['statement']}")
            if k['role_in_parent_plan']:
                s.append(f"    (planned role: {k['role_in_parent_plan']})")
    else:
        s.append('SUBSECTIONS: none.')
    s += ['', '===== THE SECTION\'S PAPER =====', ctx['paper'], '===== END OF PAPER =====']
    return '\n'.join(s)


def call(prompt, tag):
    env = dict(os.environ)
    env.pop('ANTHROPIC_API_KEY', None)
    env['TMPDIR'] = str(RH_TMP)
    err = ''
    for att in range(3):
        t = time.time()
        try:
            p = subprocess.run(['claude', '-p', '--model', MODEL, '--tools', '', '--strict-mcp-config',
                                '--no-session-persistence', '--setting-sources', '', '--output-format', 'json'],
                               input=prompt, capture_output=True, text=True, env=env, timeout=1800, cwd=CWD)
            r = json.loads(p.stdout)
            msg = r['result']
            obj = parse_obj(msg)
            raw = dict(tag=tag, model=MODEL, secs=round(time.time() - t), usage=r.get('usage'),
                       cost=r.get('total_cost_usd'), result=msg)
            json.dump(raw, open(f'{OUT}/raw/{tag}.json', 'w'), ensure_ascii=False, indent=1)
            return obj, raw
        except Exception as ex:
            err = f'{type(ex).__name__}: {ex}'[:300]
            try:
                err += ' | ' + (p.stdout[-300:] + p.stderr[-300:])
            except Exception:
                pass
            time.sleep(20 * (att + 1))
    raise RuntimeError(f'{tag}: {err}')


def parse_obj(s):
    a, b = s.find('{'), s.rfind('}')
    t = s[a:b + 1]
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        # TeX-style backslashes (\le, \sum) are invalid JSON escapes: double any backslash that does not start one
        return json.loads(re.sub(r'\\(u[0-9a-fA-F]{4}|["\\/]|[bfnrt](?![A-Za-z])|)',
                                 lambda m: m.group(0) if m.group(1) else '\\\\', t))


FORBID = re.compile(r'\b(Lean|Mathlib|sorry|formali[sz]\w*|declarations?|child units?|subunits?|unit tree)\b', re.I)
IDENT = re.compile(r'\b[A-Za-z]\w*\.[A-Za-z]\w*_\w+|\b[A-Za-z]{2,}(?:_[A-Za-z]{2,})+\b|\b[A-Z][a-z]+\.[a-z]+[A-Z]\w*')


def strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from strings(v)


def norm(t):
    t = t.replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"').replace('*', '').replace('`', '')
    return re.sub(r'\s+', ' ', t).strip().lower()


def lint(card, ctx):
    issues = []
    missing = [k for k in KEYS if k not in card]
    if missing:
        issues.append(f'missing keys: {missing}')
    text = '\n'.join(strings({k: v for k, v in card.items() if k not in ('evidence', '_meta', 'unit')}))
    for m in set(FORBID.findall(text)):
        issues.append(f'non-mathematical word: "{m}"')
    for m in set(IDENT.findall(text)):
        issues.append(f'code-style identifier: "{m}"')
    want = [k['unit'] for k in ctx['children']]
    got = [c.get('unit') for c in card.get('children_roles') or []]
    if sorted(want) != sorted(got):
        issues.append(f'children_roles ids {got} != subsections {want}')
    np = norm(ctx['paper'])
    for f, sup in (card.get('evidence') or {}).items():
        for e in sup or []:
            if isinstance(e, dict) and e.get('quote'):
                if norm(e['quote']).strip('.') not in np:
                    issues.append(f'evidence.{f}: quote not found verbatim in paper: "{e["quote"][:120]}"')
    return issues


def parent_paper(units, p):
    """(text, source) of unit p's paper: paper.md of its passed run, else of its latest run, else the editor's
    paper in the latest state (if substantial), else the draft paper."""
    x = units[p]
    for cand in (x['best'], x['latest']):
        if cand:
            path = f'{REPO}/runs/{cand[0]}/units/{p}/paper.md'
            if os.path.exists(path):
                return open(path).read(), path
    st = x['latest'][1] if x['latest'] else {}
    ed = (st.get('confirmed') or {}).get('editor') or {}
    if len(ed.get('paper') or '') > 3000:
        return ed['paper'], f"{x['latest'][0]}:{p}:confirmed.editor.paper"
    return (st.get('draft') or {}).get('paper') or '', f"{x['latest'][0] if x['latest'] else '?'}:{p}:draft.paper"


def _para_around(paper, quote, maxchars=1200):
    """The paragraph of `paper` containing `quote` (normalised match), trimmed around the quote."""
    nq = norm(quote).strip('.')
    for block in re.split(r'\n\s*\n', paper):
        if nq and nq in norm(block):
            t = re.sub(r'\s+', ' ', block.strip())
            if len(t) <= maxchars:
                return t
            i = norm(t).find(nq[:40])
            a = max(0, i - maxchars // 3)
            return ('… ' if a else '') + t[a:a + maxchars] + ' …'
    return None


def add_citing(units, ctx):
    """Locate where the parent paper uses this unit's result (one Opus call, cached in citing/<unit>.json keyed by
    the parent paper's sha256 and this unit's statement). Quotes are verified verbatim; the passages handed to the
    writer/checker are the parent paragraphs containing verified quotes."""
    u = ctx['unit']
    if not ctx['parent']:
        ctx['citing'] = None
        return ctx
    os.makedirs(f'{OUT}/citing', exist_ok=True)
    ptext, psrc = parent_paper(units, ctx['parent']['unit'])
    ctx['parent_paper'] = ptext
    key = hashlib.sha256((ptext + '\x00' + (ctx['me']['statement'] or '')).encode()).hexdigest()
    cp = f'{OUT}/citing/{u}.json'
    if os.path.exists(cp):
        old = json.load(open(cp))
        if old.get('key') == key:
            ctx['citing'] = old
            return ctx
    prompt = (open(f'{OUT}/prompts/locate.md').read()
              + f"\nSUBSECTION TITLE: {ctx['title']}\nSUBSECTION STATEMENT: {ctx['me']['statement']}\n"
              + f"SUBSECTION PRECISE STATEMENT: {ctx['me']['precise_statement']}\n\n===== PARENT PAPER =====\n"
              + ptext + '\n===== END OF PARENT PAPER =====')
    res, raw = call(prompt, f'{u}.locate')
    passages = []
    for use in res.get('uses') or []:
        q = use.get('quote') or ''
        para = _para_around(ptext, q)
        passages.append(dict(where=use.get('where') or '?', quote=q, purpose=use.get('purpose'),
                             verified=para is not None, text=para or q))
    passages = [x for x in passages if x['verified']] or passages[:0]
    out = dict(unit=u, parent=ctx['parent']['unit'], parent_paper=psrc, key=key, label=res.get('label'),
               stated_at=res.get('stated_at'), found=bool(passages), passages=passages, raw=res,
               cost=raw.get('cost'))
    json.dump(out, open(cp, 'w'), ensure_ascii=False, indent=1)
    ctx['citing'] = out
    return ctx


def check_interp(ctx, card, tag):
    body = {k: card.get(k) for k in ('unit', 'title', 'one_sentence', 'problem_solved', 'why_introduced')}
    body['grounding'] = card.get('grounding')
    body['evidence'] = {k: (card.get('evidence') or {}).get(k) for k in INTERP}
    prompt = (open(f'{OUT}/prompts/check_interp.md').read() + render_inputs(ctx)
              + '\n\n===== THE CARD (interpretive fields) TO CHECK =====\n' + json.dumps(body, ensure_ascii=False, indent=1))
    res, raw = call(prompt, tag)
    res['_flagged'] = [f for f in INTERP if (res.get(f) or {}).get('verdict') != 'ok']
    return res, raw


def interp_record(chk):
    """Per-field grounding step + truth verdict summarised from a check_interp result."""
    out = {}
    for f in INTERP:
        r = chk.get(f) or {}
        truths = [c.get('truth') for c in r.get('claims') or []]
        truth = 'false' if 'false' in truths else 'undecidable' if 'undecidable' in truths else 'true'
        out[f] = dict(grounding_step=r.get('grounding_step'), grounding_quote=r.get('grounding_quote'),
                      grounding=r.get('grounding'), truth=truth, n_claims=len(truths), verdict=r.get('verdict'))
    return out


def lint_interp(card, ctx):
    issues = []
    g = card.get('grounding') or {}
    for f in INTERP:
        q = (g.get(f) or {}).get('quote')
        if not q:
            issues.append(f'grounding.{f}: missing quote')
            continue
        hay = norm(ctx['paper']) + ' ' + norm(ctx.get('parent_paper') or '')
        if norm(q).strip('.') not in hay:
            issues.append(f'grounding.{f}: quote not found verbatim in this or the parent paper: "{q[:120]}"')
    return issues


def check(ctx, card, tag):
    body = {k: card.get(k) for k in KEYS}
    prompt = (open(f'{OUT}/prompts/check.md').read() + render_inputs(ctx) + '\n\n===== THE CARD TO CHECK =====\n'
              + json.dumps(body, ensure_ascii=False, indent=1))
    res, raw = call(prompt, tag)
    verdicts = {f: (res.get('fields', {}).get(f) or {}).get('verdict', 'missing') for f in FACTUAL}
    res['_flagged'] = [f for f, v in verdicts.items() if v != 'supported']
    return res, raw


def _dump(obj, path):
    tmp = path + '.tmp'
    json.dump(obj, open(tmp, 'w'), ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _revise_prompt(inputs, card, notes, lint_issues, only_interp=False):
    head = open(f'{OUT}/prompts/revise.md').read()
    if only_interp:
        head = ('THIS REVISION CONCERNS ONLY THE INTERPRETIVE FIELDS problem_solved and why_introduced (with their '
                'grounding and evidence entries). Return the complete card, but leave every other field exactly as '
                'it is.\n\n') + head
    body = {k: card.get(k) for k in KEYS}
    body['grounding'] = card.get('grounding')
    return (head + open(f'{OUT}/prompts/writer.md').read() + inputs
            + '\n\n===== YOUR CARD =====\n' + json.dumps(body, ensure_ascii=False, indent=1)
            + '\n\n===== CHECKER VERDICTS (flagged fields) =====\n' + json.dumps(notes, ensure_ascii=False, indent=1)
            + '\n\n===== AUTOMATIC LINT ISSUES =====\n' + ('\n'.join(lint_issues) or 'none'))


def build(units, u, log):
    """Full card for a unit (rules v2: factual fields checked against the paper, interpretive fields checked for
    grounding + truth)."""
    ctx = add_citing(units, context(units, u))
    inputs = render_inputs(ctx)
    wp = open(f'{OUT}/prompts/writer.md').read() + inputs
    with open(f'{OUT}/prompts/units/{u}.writer.txt', 'w') as f:
        f.write(wp)
    card, raw_w = call(wp, f'{u}.write')
    card['unit'] = u
    costs = [raw_w.get('cost') or 0, (ctx.get('citing') or {}).get('cost') or 0]
    l1 = lint(card, ctx) + lint_interp(card, ctx)
    chk, raw_c = check(ctx, card, f'{u}.check')
    chi, raw_i = check_interp(ctx, card, f'{u}.check_interp')
    costs += [raw_c.get('cost') or 0, raw_i.get('cost') or 0]
    flagged1 = chk['_flagged'] + chi['_flagged']
    rec = dict(unit=u, rules='v2', check1=chk, check_interp1=chi, lint1=l1,
               initial_pass=(not flagged1 and not l1), revised=False)
    final, fchk, fchi, flint = card, chk, chi, l1
    if not rec['initial_pass']:
        notes = {f: chk['fields'].get(f) for f in chk['_flagged']}
        notes.update({f: chi.get(f) for f in chi['_flagged']})
        rp = _revise_prompt(inputs, card, notes, l1)
        with open(f'{OUT}/prompts/units/{u}.revise.txt', 'w') as f:
            f.write(rp)
        rev, raw_r = call(rp, f'{u}.revise')
        rev['unit'] = u
        l2 = lint(rev, ctx) + lint_interp(rev, ctx)
        chk2, raw_c2 = check(ctx, rev, f'{u}.recheck')
        chi2, raw_i2 = check_interp(ctx, rev, f'{u}.recheck_interp')
        costs += [raw_r.get('cost') or 0, raw_c2.get('cost') or 0, raw_i2.get('cost') or 0]
        rec.update(revised=True, check2=chk2, check_interp2=chi2, lint2=l2,
                   revised_fields=sorted(set(flagged1) | ({'(lint)'} if l1 else set())))
        final, fchk, fchi, flint = rev, chk2, chi2, l2
    if fchi['_flagged']:
        final, fchi, c_e = enforce_interp(ctx, final, fchi, f'{u}.enforce')
        costs.append(c_e)
        rec.update(enforced=True, check_interp3=fchi)
    final_flagged = fchk['_flagged'] + fchi['_flagged']
    rec['final_pass'] = not final_flagged and not flint
    out = {k: final.get(k) for k in KEYS}
    out['grounding'] = final.get('grounding')
    out['_kind'] = dict(KIND)
    out['_meta'] = dict(run=ctx['run'], paper=ctx['paper_path'], paper_sha256=ctx['paper_sha256'],
                        parent=ctx['parent']['unit'] if ctx['parent'] else None,
                        children=[k['unit'] for k in ctx['children']], model=MODEL, rules='v2',
                        initial_pass=rec['initial_pass'], revised=rec['revised'], final_pass=rec['final_pass'],
                        final_flagged=final_flagged if rec['revised'] else [],
                        final_lint=rec.get('lint2', []), interp=interp_record(fchi),
                        citing_found=bool((ctx.get('citing') or {}).get('found')) if ctx['parent'] else None,
                        cost_usd=round(sum(costs), 3), built=time.strftime('%Y-%m-%dT%H:%M:%S'))
    rec['cost_usd'] = out['_meta']['cost_usd']
    _dump(rec, f'{OUT}/checks/{u}.json')
    _dump(out, f'{OUT}/cards/{u}.json')
    return rec


def interp_pass(units, u):
    """Rules-v2 pass over an EXISTING card: check the interpretive fields (grounding + truth), revise them once if
    needed, recheck, record grounding step and truth verdict. Only problem_solved, why_introduced, grounding and
    their evidence entries may change. A null interpretive field (dropped earlier) is restored from cards_prev/ as
    the draft. Previous card kept in cards_prev_interp/."""
    path = f'{OUT}/cards/{u}.json'
    card = json.load(open(path))
    before = {f: card.get(f) for f in INTERP}
    draft = json.loads(json.dumps(card))
    restored = []
    for f in INTERP:
        if not draft.get(f):
            pp = f'{OUT}/cards_prev/{u}.json'
            if os.path.exists(pp):
                prev = json.load(open(pp))
                if prev.get(f):
                    draft[f] = prev[f]
                    draft.setdefault('evidence', {})[f] = (prev.get('evidence') or {}).get(f)
                    restored.append(f)
    ctx = add_citing(units, context(units, u))
    inputs = render_inputs(ctx)
    costs = [(ctx.get('citing') or {}).get('cost') or 0]
    chi, raw_i = check_interp(ctx, draft, f'{u}.v2.check_interp')
    costs.append(raw_i.get('cost') or 0)
    rec = dict(unit=u, rules='v2', restored_from_prev=restored, check_interp1=chi, revised=False,
               initial_pass=not chi['_flagged'])
    final, fchi = draft, chi
    if chi['_flagged']:
        notes = {f: chi.get(f) for f in chi['_flagged']}
        rp = _revise_prompt(inputs, draft, notes, [], only_interp=True)
        with open(f'{OUT}/prompts/units/{u}.v2.revise.txt', 'w') as fh:
            fh.write(rp)
        rev, raw_r = call(rp, f'{u}.v2.revise')
        new = json.loads(json.dumps(draft))
        for f in chi['_flagged']:
            if f in rev:
                new[f] = rev[f]
                new.setdefault('evidence', {})[f] = (rev.get('evidence') or {}).get(f, new['evidence'].get(f))
        if isinstance(rev.get('grounding'), dict):
            new['grounding'] = rev['grounding']
        chi2, raw_i2 = check_interp(ctx, new, f'{u}.v2.recheck_interp')
        costs += [raw_r.get('cost') or 0, raw_i2.get('cost') or 0]
        rec.update(revised=True, revised_fields=chi['_flagged'], check_interp2=chi2,
                   lint_interp=lint_interp(new, ctx), forbidden=[i for i in lint(new, ctx) if 'evidence' not in i])
        final, fchi = new, chi2
    rec['final_pass'] = not fchi['_flagged']
    ir = interp_record(fchi)
    g = final.get('grounding') if isinstance(final.get('grounding'), dict) else {}
    for f in INTERP:   # fill grounding from the checker when the card has none (cards written under rules v1)
        if not (g.get(f) or {}).get('quote'):
            g[f] = dict(where=ir[f]['grounding_step'], quote=ir[f]['grounding_quote'], source='checker')
    final['grounding'] = g
    final['_kind'] = dict(KIND)
    meta = dict(final.get('_meta') or {})
    meta.update(rules='v2', interp=ir, interp_initial_pass=rec['initial_pass'], interp_revised=rec['revised'],
                interp_final_pass=rec['final_pass'], interp_restored=restored,
                citing_found=bool((ctx.get('citing') or {}).get('found')) if ctx['parent'] else None,
                interp_pass_at=time.strftime('%Y-%m-%dT%H:%M:%S'),
                cost_usd=round((meta.get('cost_usd') or 0) + sum(costs), 3))
    if restored and meta.get('dropped'):
        meta['dropped'] = [f for f in meta['dropped'] if f not in restored]
    final['_meta'] = meta
    ordered = {k: final.get(k) for k in KEYS}
    ordered.update({k: final[k] for k in ('grounding', '_kind', '_meta')})
    rec['changed'] = [f for f in INTERP if ordered.get(f) != before.get(f)]
    rec['cost_usd'] = round(sum(costs), 3)
    os.makedirs(f'{OUT}/cards_prev_interp', exist_ok=True)
    if not os.path.exists(f'{OUT}/cards_prev_interp/{u}.json'):
        _dump(card, f'{OUT}/cards_prev_interp/{u}.json')
    os.makedirs(f'{OUT}/checks_interp', exist_ok=True)
    _dump(rec, f'{OUT}/checks_interp/{u}.json')
    _dump(ordered, path)
    return rec


def needs(units, u, force):
    p = f'{OUT}/cards/{u}.json'
    if force or not os.path.exists(p):
        return True
    try:
        old = json.load(open(p))['_meta']
    except Exception:
        return True
    run = units[u]['best'][0]
    return old.get('paper_sha256') != sha(f'{REPO}/runs/{run}/units/{u}/paper.md') or old.get('run') != run


def summary(units):
    passed = [u for u in units if units[u]['best']]
    skipped = [u for u in units if not units[u]['best']]
    recs = {}
    for u in passed:
        p = f'{OUT}/checks/{u}.json'
        if os.path.exists(p):
            recs[u] = json.load(open(p))
    n = len(recs)
    ip = sum(r['initial_pass'] for r in recs.values())
    fp = sum(r['final_pass'] for r in recs.values())
    from collections import Counter
    flag_c, lint_c, fin_c = Counter(), Counter(), Counter()
    for r in recs.values():
        flag_c.update(r['check1']['_flagged'])
        for i in r['lint1']:
            lint_c[i.split(':')[0]] += 1
        if r['revised']:
            fin_c.update(r['check2']['_flagged'])
    cost = sum(r.get('cost_usd', 0) for r in recs.values())
    L = ['# Reader cards — summary', '', f'Generated {time.strftime("%Y-%m-%d %H:%M")} by build_cards.py (model {MODEL}).', '',
         f'- Live concept units (TR3 store, status in skeleton/active/passed/lean_open): {len(units)}',
         f'- Passed (state outcome=passed, stage=done, paper.md present, latest such run): {len(passed)}',
         f'- Cards written: {n}' + (f' (missing: {sorted(set(passed) - set(recs))})' if set(passed) - set(recs) else ''),
         f'- Check pass rate, first draft (all fields supported by the checker AND lint clean): {ip}/{n}'
         + (f' = {ip / n:.0%}' if n else ''),
         f'- Revised once: {n - ip}; pass after revision (fresh recheck): {fp}/{n}' + (f' = {fp / n:.0%}' if n else ''),
         f'- Cost: ${cost:.2f} (writer + checker + revision + recheck)', '',
         '## Runs used', '']
    rc = Counter(units[u]['best'][0] for u in passed)
    L += [f'- {r}: {c} units' for r, c in sorted(rc.items())]
    L += ['', '## Typical revisions (fields flagged by the first check)', '',
          '| field | flagged |', '|---|---|'] + [f'| {f} | {c} |' for f, c in flag_c.most_common()]
    L += ['', 'Lint issues on first drafts (deterministic: forbidden words, code identifiers, quote not verbatim, children ids):', '']
    L += [f'- {k}: {c}' for k, c in lint_c.most_common()] or ['- none']
    ex = []
    for u, r in sorted(recs.items()):
        for f in r['check1']['_flagged']:
            note = (r['check1']['fields'].get(f) or {}).get('note', '')
            if note:
                ex.append(f'- {u} / {f} ({r["check1"]["fields"][f].get("verdict")}): {note[:300]}')
    L += ['', 'Typical kinds of revision seen in the checker notes: (1) overstated claims (e.g. "equivalent to" where the',
          'paper proves one direction, "the full gain" where a loss term remains); (2) facts taken from the parent context',
          'or general knowledge put into problem_solved/new_concept instead of what the section\'s paper says;',
          '(3) known_results_used listing subsection results or appendix lemmas proved in the section rather than cited',
          'literature; (4) dropped hypotheses or factors in one_sentence; (5) why_introduced attributing to this section a',
          'role the parent assigns to a sibling result. Residual flags after the one revision are recorded per card in',
          '`_meta.final_flagged` (full notes in checks/<unit>.json, check2); they are mostly single-field nuances.',
          '', 'Note: rebuilding is keyed on the unit\'s own paper.md; a card that quotes a subsection/parent statement is',
          'not rebuilt when only that neighbour changes (use --units U --force).']
    L += ['', '### Sample checker notes', ''] + ex[:15]
    L += ['', '## Still flagged after the one revision', '']
    still = [(u, r) for u, r in sorted(recs.items()) if not r['final_pass']]
    L += [f'- {u}: fields {r["check2"]["_flagged"]}; lint {r.get("lint2")}' for u, r in still] or ['- none']
    L += ['', '## Units skipped (not passed yet)', '']
    L += [f'- {u}: ' + ', '.join(f'{a} {b}/{c}' for a, b, c in units[u]['runs']) for u in skipped] or ['- none']
    L += ['', 'To add them later: re-run `build_cards.py` — it builds only units with no card or whose paper.md sha256 changed.',
          'New cards are built under rules v2 (below). `build_cards.py --interp-pass` re-checks interpretive fields of existing cards.']
    L += summary_v2()
    L += ['', RULES_V2]
    open(f'{OUT}/SUMMARY.md', 'w').write('\n'.join(L) + '\n')
    json.dump({u: dict(run=units[u]['best'][0] if units[u]['best'] else None, parent=units[u]['parent'],
                       children=units[u]['children'], passed=bool(units[u]['best']),
                       card=os.path.exists(f'{OUT}/cards/{u}.json')) for u in units},
              open(f'{OUT}/manifest.json', 'w'), indent=1)


def enforce_interp(ctx, card, chk, tag):
    """Apply the v2 rule to fields still not ok after the revision: delete false claims, make undecidable ones
    conservative, trim purposes the citing step does not use (prompts/enforce_interp.md); then recheck."""
    bad = {f: chk.get(f) for f in INTERP if (chk.get(f) or {}).get('verdict') != 'ok'}
    todo = {f: dict(text=card.get(f), grounding=v.get('grounding'), fix=v.get('fix'),
                    claims=[c for c in v.get('claims') or [] if c.get('truth') != 'true']) for f, v in bad.items()}
    prompt = (open(f'{OUT}/prompts/enforce_interp.md').read() + render_inputs(ctx)
              + '\n\n===== TO EDIT =====\n' + json.dumps(todo, ensure_ascii=False, indent=1))
    res, raw = call(prompt, tag)
    new = json.loads(json.dumps(card))
    for f in bad:
        if isinstance(res.get(f), str) and res[f].strip():
            new[f] = res[f].strip()
    chk2, raw2 = check_interp(ctx, new, tag + '_recheck')
    return new, chk2, (raw.get('cost') or 0) + (raw2.get('cost') or 0)


def enforce_pass(units, u):
    """For a card whose rules-v2 interpretive check is still not ok: enforce once, recheck, record."""
    rp = f'{OUT}/checks_interp/{u}.json'
    rec = json.load(open(rp))
    if rec.get('final_pass') or rec.get('enforced'):
        return rec
    path = f'{OUT}/cards/{u}.json'
    card = json.load(open(path))
    ctx = add_citing(units, context(units, u))
    last = rec.get('check_interp2') or rec['check_interp1']
    new, chk3, cost = enforce_interp(ctx, card, last, f'{u}.v2.enforce')
    edited = [f for f in INTERP if new.get(f) != card.get(f)]
    rec.update(enforced=True, enforced_fields=edited, check_interp3=chk3, final_pass=not chk3['_flagged'],
               changed=sorted(set(rec.get('changed') or []) | set(edited)),
               cost_usd=round((rec.get('cost_usd') or 0) + cost, 3))
    meta = new['_meta']
    meta.update(interp=interp_record(chk3), interp_final_pass=rec['final_pass'], interp_enforced=edited,
                cost_usd=round((meta.get('cost_usd') or 0) + cost, 3))
    _dump(rec, rp)
    _dump(new, path)
    return rec


def write_changed(extra=()):
    """changed_cards.json: cards whose interpretive fields changed in the rules-v2 pass (plus cards newly (re)built),
    so downstream texts (explainer) can refresh those paragraphs."""
    path = f'{OUT}/changed_cards.json'
    old = json.load(open(path)) if os.path.exists(path) else {}
    ch = dict(old.get('cards') or {})
    for f in sorted(os.listdir(f'{OUT}/checks_interp')) if os.path.isdir(f'{OUT}/checks_interp') else []:
        r = json.load(open(f'{OUT}/checks_interp/{f}'))
        if r.get('changed'):
            ch[r['unit']] = dict(fields=r['changed'], reason='rules-v2 interpretive check',
                                 restored=r.get('restored_from_prev') or [])
    for u in extra:
        ch[u] = dict(fields=INTERP + FACTUAL, reason='card (re)built')
    _dump(dict(updated=time.strftime('%Y-%m-%dT%H:%M:%S'), n=len(ch),
               note='cards whose problem_solved/why_introduced text changed; previous versions in cards_prev_interp/',
               cards=dict(sorted(ch.items()))), path)


RULES_V2 = """## Card rules v2 (user-approved 2026-11-29)

Two kinds of fields, checked differently.

- FACTUAL (title, one_sentence, new_concept, key_idea, children_roles, known_results_used, difficulty_note):
  must be supported by the section's paper (prompts/check.md).
- INTERPRETIVE (problem_solved, why_introduced): motivation is usually not written in papers, so inference is
  allowed, but each must be (1) GROUNDED - it matches where the result is actually used: the parent section's step
  that cites this unit (parent paper text around the citation, located by prompts/locate.md and verified verbatim,
  citing/<unit>.json); for children-facing claims, the step of this section that uses them; the claimed purpose must
  be what that step uses it for; and (2) TRUE - counterfactual/motivational claims are judged for mathematical
  correctness and consistency with the paper's route: true / false / undecidable (prompts/check_interp.md).
  False -> removed; undecidable -> rewritten to a conservative form stating only what is grounded.
  Cards mark these fields `_kind: {"problem_solved": "interpretation", "why_introduced": "interpretation"}` so pages
  can label them "解读 / interpretation"; `grounding` holds the citing step + quote; `_meta.interp` holds, per field,
  grounding_step, grounding verdict and truth verdict.
"""


def summary_v2():
    d = f'{OUT}/checks_interp'
    if not os.path.isdir(d):
        return []
    recs = [json.load(open(f'{d}/{f}')) for f in sorted(os.listdir(d)) if f.endswith('.json')]
    n = len(recs)
    if not n:
        return []
    from collections import Counter
    ip = sum(r['initial_pass'] for r in recs)
    fp = sum(r['final_pass'] for r in recs)
    chg = [r for r in recs if r.get('changed')]
    g1, t1, g2, t2 = Counter(), Counter(), Counter(), Counter()
    for r in recs:
        a = interp_record(r['check_interp1'])
        b = interp_record(r.get('check_interp4') or r.get('check_interp3') or r.get('check_interp2') or r['check_interp1'])
        for f in INTERP:
            g1[a[f]['grounding']] += 1; t1[a[f]['truth']] += 1
            g2[b[f]['grounding']] += 1; t2[b[f]['truth']] += 1
    cit = [json.load(open(f'{OUT}/citing/{r["unit"]}.json')) for r in recs if os.path.exists(f'{OUT}/citing/{r["unit"]}.json')]
    L = ['', '## Rules-v2 pass over the interpretive fields', '',
         f'- Cards checked: {n} (both fields each = {2 * n} fields); parent citing passage located for '
         f'{sum(c["found"] for c in cit)}/{len(cit)} non-root cards',
         f'- Both fields ok at first check: {ip}/{n}; revised once: {n - ip}; ok after the revision (fresh recheck): '
         f'{sum(not (r.get("check_interp2") or r["check_interp1"])["_flagged"] for r in recs)}/{n}; ok at the end: {fp}/{n}',
         f'- Still not ok after the revision -> rule enforced once (false claims removed, undecidable made conservative, '
         f'prompts/enforce_interp.md): {sum(bool(r.get("enforced")) for r in recs)} cards; ok after that: '
         f'{sum(bool(r.get("enforced")) and not r["check_interp3"]["_flagged"] for r in recs)}',
         f'- Still not ok after that -> field replaced by the conservative grounded form (conservative_fix.py, '
         f'prompts/conservative_interp.md; a field still judged false would be set to null): '
         f'{sum(bool(r.get("conservative")) for r in recs)} cards; ok after that: '
         f'{sum(bool(r.get("conservative")) and r["final_pass"] for r in recs)}; nulled: '
         f'{[r["unit"] for r in recs if r.get("nulled")] or "none"}',
         f'- Cards whose interpretive text changed: {len(chg)} (listed in changed_cards.json)',
         f'- Restored previously dropped interpretive fields: ' + (', '.join(f'{r["unit"]}:{r["restored_from_prev"]}' for r in recs if r.get('restored_from_prev')) or 'none'),
         f'- Grounding verdicts (fields), first check: {dict(g1)}; final: {dict(g2)}',
         f'- Truth verdicts (worst claim per field), first check: {dict(t1)}; final: {dict(t2)}', '',
         'Still not ok at the end (recorded in the card `_meta.interp`):', '']
    for r in recs:
        if not r['final_pass']:
            b = interp_record(r.get('check_interp4') or r.get('check_interp3') or r.get('check_interp2') or r['check_interp1'])
            L.append(f'- {r["unit"]}: ' + '; '.join(f'{f} grounding={b[f]["grounding"]} truth={b[f]["truth"]}'
                                                    for f in INTERP if b[f]['verdict'] != 'ok'))
    if fp == n:
        L.append('- none')
    return L


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--units', nargs='*')
    ap.add_argument('--jobs', type=int, default=6)
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--summary-only', action='store_true')
    ap.add_argument('--enforce', action='store_true',
                    help='apply the v2 rule (remove false / conservative undecidable) to cards still not ok')
    ap.add_argument('--interp-pass', action='store_true',
                    help='rules-v2 check (+1 revision) of the interpretive fields of existing cards')
    a = ap.parse_args()
    for d in ('cards', 'checks', 'raw', 'prompts/units'):
        os.makedirs(f'{OUT}/{d}', exist_ok=True)
    os.makedirs(CWD, exist_ok=True)
    units = discover()
    passed = [u for u in units if units[u]['best']]
    todo = [u for u in passed if (not a.units or u in a.units) and needs(units, u, a.force)]
    if a.limit:
        todo = todo[:a.limit]
    print(f'live {len(units)}  passed {len(passed)}  skipped {len(units) - len(passed)}  to build {len(todo)}', flush=True)
    if a.enforce:
        todo3 = []
        for u in passed:
            p_ = f'{OUT}/checks_interp/{u}.json'
            if os.path.exists(p_) and (not a.units or u in a.units):
                r_ = json.load(open(p_))
                if not r_.get('final_pass') and not r_.get('enforced'):
                    todo3.append(u)
        print(f'enforce: {len(todo3)} cards', flush=True)

        def job3(u):
            try:
                r = enforce_pass(units, u)
                return u, f"ok final={r['final_pass']} edited={r.get('enforced_fields')}"
            except Exception as ex:
                return u, f'FAIL {ex}'[:400]
        with cf.ThreadPoolExecutor(a.jobs) as ex:
            for u, msg in ex.map(job3, todo3):
                print(time.strftime('%H:%M:%S'), u, msg, flush=True)
        write_changed()
        summary(units)
        return
    if a.interp_pass:
        todo2 = [u for u in passed if os.path.exists(f'{OUT}/cards/{u}.json') and (not a.units or u in a.units)
                 and (a.force or not os.path.exists(f'{OUT}/checks_interp/{u}.json'))]
        if a.limit:
            todo2 = todo2[:a.limit]
        print(f'interp pass: {len(todo2)} cards', flush=True)

        def job2(u):
            try:
                r = interp_pass(units, u)
                return u, (f"ok initial={r['initial_pass']} final={r['final_pass']} changed={r['changed']} "
                           f"restored={r['restored_from_prev']} ${r['cost_usd']}")
            except Exception as ex:
                return u, f'FAIL {ex}'[:400]
        with cf.ThreadPoolExecutor(a.jobs) as ex:
            for u, msg in ex.map(job2, todo2):
                print(time.strftime('%H:%M:%S'), u, msg, flush=True)
        write_changed()
        summary(units)
        return
    if a.dry_run:
        for u in todo:
            print(' ', u, units[u]['best'][0], 'parent', units[u]['parent'], 'children', units[u]['children'])
        print('skipped:', [u for u in units if not units[u]['best']])
        return
    if not a.summary_only:
        def job(u):
            try:
                r = build(units, u, None)
                return u, f"ok initial_pass={r['initial_pass']} final_pass={r['final_pass']} ${r['cost_usd']}"
            except Exception as ex:
                return u, f'FAIL {ex}'[:400]
        with cf.ThreadPoolExecutor(a.jobs) as ex:
            for u, msg in ex.map(job, todo):
                print(time.strftime('%H:%M:%S'), u, msg, flush=True)
        if todo:
            write_changed(extra=todo)
    summary(units)


if __name__ == '__main__':
    main()
