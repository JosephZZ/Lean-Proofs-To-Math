"""Sync the method page and its panels with the summary-and-statement protocol."""
import json
from pathlib import Path
import re

WORK = Path(__file__).resolve().parent.parent
NOTES = WORK.parent / 'rh-notes/rh-graph-notes'
METHOD = NOTES / 'paper-compact/method-overview'
RESULTS = WORK / 'summarytest_nolemma/strict/results.json'
COUNTS = WORK / 'named/NAMED_COUNTS.json'


def json_assign(text, prefix, update):
    pattern = re.compile(r'(' + re.escape(prefix) + r')(\{.*?\})(\);|;)', re.M)
    def replace(match):
        data = json.loads(match[2])
        data.update(update)
        return match[1] + json.dumps(data, ensure_ascii=False) + match[3]
    text, number = pattern.subn(replace, text, count=1)
    assert number == 1, prefix
    return text


def main():
    counts = json.loads(COUNTS.read_text())
    named, lemmas, cited = (counts[key] for key in
                           ('named_results', 'level1_routine_lemmas', 'level0_citations'))
    totals = json.loads(RESULTS.read_text())['totals']
    sufficient, partial, insufficient, unjudged = (totals[key] for key in
        ('sufficient', 'partial', 'insufficient', 'unjudged'))
    assert sum(totals.values()) == 113 and unjudged == 0
    en_scores = f'{sufficient} sufficient, {partial} partial, {insufficient} insufficient'
    zh_scores = f'{sufficient} 个足够，{partial} 个部分足够，{insufficient} 个不足'
    en_input = 'The selected core idea and the precise statement of the target theorem.'
    zh_input = '只给核心思路与目标定理的精确命题。'
    en_protocol = 'The reader receives the selected core idea and the target statement. It writes a proof sketch in a fresh session with tools disabled. A separate judge reads the frozen sketch alongside the reference and identifies substantive gaps.'
    zh_protocol = '接收者只拿到核心思路和目标定理的命题，在禁用工具的新会话中写出证明梗概。独立评审对照参考证明审读梗概，指出实质缺口。'
    page = METHOD / 'index.html'
    text = page.read_text()
    text = (text.replace('62 propositions', f'{named} propositions').replace('633 lemmas', f'{lemmas} lemmas')
            .replace('872 cited results', f'{cited} cited results')
            .replace('62 个命题', f'{named} 个命题').replace('633 个引理', f'{lemmas} 个引理')
            .replace('872 个引用结果', f'{cited} 个引用结果')
            .replace('564,311', '565,792').replace('346,056', '346,084')
            .replace('178,928', '179,050')
            .replace('只凭总结（无提纲）→ 证明梗概', '核心思路与目标命题 → 证明梗概')
            .replace('卡住 → 两位判官归类 · 一位决定（事后）', '独立评审对照参考证明')
            .replace('summary, no outline', 'core idea and target statement')
            .replace('rebuilds a proof sketch from the summary alone (children as black boxes, no outline) and, when stuck, we name the missing concept or add the detail', 'attempts a sketch from the core idea and target statement')
            .replace('只凭总结（子概念当黑箱、不给提纲）重建证明梗概，卡住就命名缺的新概念或补细节', '凭核心思路和目标命题尝试写出证明梗概')
            .replace('③ 接收者检验，直到总结足够', '③ 接收者写梗概，独立评审对照参考证明')
            .replace('③ Receiver check, repeated until the summary suffices', '③ Receiver sketches the proof and an independent judge checks it')
            .replace('story_teaser_zh.svg','story_teaser_strict_zh.svg')
            .replace('story_teaser_en.svg','story_teaser_strict_en.svg'))
    text = re.sub(r'(<img class="cfig" data-l="en" src="story_teaser_strict_en\.svg" [^>]*?alt=")[^"]*(")', lambda m: m[1] +
                  'Five stages from Lean proof to Explanation Graph. The receiver sketches from the core idea and target statement. A separate judge compares it with the reference.' + m[2],
                  text, count=1)
    text = re.sub(r'(<img class="cfig" data-l="zh" src="story_teaser_strict_zh\.svg" [^>]*?alt=")[^"]*(")', lambda m: m[1] +
                  '从 Lean 证明到解释图的五个阶段。接收者凭核心思路与目标命题写梗概，独立评审对照参考证明。' + m[2],
                  text, count=1)
    bar = ''.join(f'<div style="flex:{n};background:{color}">{n}</div>'
                  for n, color in ((sufficient, 'var(--check)'), (partial, '#a05a19'), (insufficient, '#a23b3b')) if n)
    text = re.sub(r'(<div class="ovbar" role="img" data-i18a="s5bar">).*?</div></div>',
                  lambda match: match[1] + bar + '</div>', text, count=1)
    text = text.replace('<span data-i18h="s5s1t"></span></div></div>',
                        '<span data-i18h="s5s1t"></span></div>'
                        '<div class="ovstat"><b data-i18h="s5s2n"></b><span data-i18h="s5s2t"></span></div>'
                        '<div class="ovstat"><b data-i18h="s5s3n"></b><span data-i18h="s5s3t"></span></div></div>', 1)
    for lang, values in [
        ('en', dict(s5h='Can the reader sketch the proof?', s5p=en_protocol, s5bar=en_scores,
                    s5s1n=str(sufficient), s5s1t='sufficient', s5s2n=str(partial), s5s2t='partial',
                    s5s3n=str(insufficient), s5s3t='insufficient', s5a_h='What the reader sees', s5a_b=en_input,
                    s5a_r='reader drafts', s5b_h='Reader proof sketch',
                    s5b_b='Main steps and any gaps the reader could identify.',
                    s5note='Reader GPT-5.4 mini, judge GPT-5.5. Each of the 113 summaries was judged once.',
                    s5loop='A substantive gap identifies where the summary needs a clearer claim or mechanism.')),
        ('zh', dict(s5h='接收者能写出证明梗概吗？', s5p=zh_protocol, s5bar=zh_scores,
                    s5s1n=str(sufficient), s5s1t='个足够', s5s2n=str(partial), s5s2t='个部分足够',
                    s5s3n=str(insufficient), s5s3t='个不足', s5a_h='接收者看到的材料', s5a_b=zh_input,
                    s5a_r='写出梗概', s5b_h='接收者写出的证明梗概',
                    s5b_b='主要步骤，以及接收者发现的缺口。',
                    s5note='接收者用 GPT-5.4 mini，评审用 GPT-5.5。每段总结独立评审一次。',
                    s5loop='实质缺口指出总结应补充哪个命题或关键做法。'))]:
        text = json_assign(text, f'Object.assign(L.{lang},', values)
    io_zh = [
        ['输入', zh_input], ['输出', '证明梗概及接收者标出的缺口。'],
        ['评审', '独立评审对照参考证明，指出实质缺口。'], ['结果', zh_scores],
    ]
    recv_zh = {'t': '③ 接收者检验：根据核心思路写证明梗概', 'w': 'agent', 'c': 'agent', 'io': io_zh,
               'side': [['与 (b) 的关系', '(b) 使用提纲写证明草稿。这里检验核心思路能传达多少推理。']]}
    text, n = re.subn(r'^recv:\{.*\},$', lambda _: 'recv:' + json.dumps(recv_zh, ensure_ascii=False) + ',',
                      text, count=1, flags=re.M)
    assert n == 1
    details = {
        'recv.t': '③ Receiver check: sketch from the core idea and target statement',
        'recv.io.0.0': 'Input', 'recv.io.0.1': en_input, 'recv.io.1.0': 'Output',
        'recv.io.1.1': 'A proof sketch and gaps reported by the reader.',
        'recv.io.2.0': 'Judge', 'recv.io.2.1': 'A separate judge compares the frozen sketch against the reference proof.',
        'recv.io.3.0': 'Result', 'recv.io.3.1': en_scores, 'recv.side.0.0': 'Relation to (b)',
        'recv.side.0.1': 'Step (b) uses the outline to draft a proof. This check measures how much reasoning the core idea conveys.',
    }
    match = re.search(r'^const D_EN_LEAVES=(\{.*\});$', text, re.M)
    data = {k: v for k, v in json.loads(match[1]).items() if not k.startswith('recv.')}
    data.update(details)
    text = text[:match.start(1)] + json.dumps(data, ensure_ascii=False) + text[match.end(1):]
    page.write_text(text)
    findings = METHOD / 'findings_tab.js'
    text = findings.read_text()
    replacements = iter([zh_protocol + ' <b>' + zh_scores + '。</b>',
                         en_protocol + ' <b>' + en_scores + '.</b>'])
    text, n = re.subn(r"l_rc:'(?:\\'|[^'])*',rc_hist:'(?:\\'|[^'])*'", lambda _: 'l_rc:' +
                      json.dumps(next(replacements), ensure_ascii=False) + ",rc_hist:''", text)
    assert n == 2
    findings.write_text(text)
    panel = METHOD / 'build_panel_details.py'
    text = panel.read_text()
    start = text.index(" 'recv': (", text.index('EXTRA_DOC ='))
    end = text.index(" 'truth': (", start)
    recv = [
        '<h4>总结充分性检验</h4><p>' + zh_protocol + '</p><p>' + zh_scores + '。</p>',
        '<h4>Summary sufficiency check</h4><p>' + en_protocol + '</p><p>' + en_scores + '.</p>',
    ]
    text = text[:start] + " 'recv': (" + ',\n  '.join(repr(value) for value in recv) + '),\n' + text[end:]
    text = re.sub(r"^ \('recv',.*src_post/summary_.*\n", '', text, flags=re.M)
    import importlib.util
    spec = importlib.util.spec_from_file_location('strict_runner', RESULTS.with_name('run.py'))
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    post = NOTES / 'method/src_post'
    (post / 'summary_strict_receiver.md').write_text(runner.RECEIVER_INSTRUCTIONS + '\n')
    (post / 'summary_strict_judge.md').write_text(runner.JUDGE_INSTRUCTIONS + '\n')
    strict_prompts = [
        ('recv', '接收者提示词（GPT-5.4 mini）', 'Reader prompt (GPT-5.4 mini)',
         'src_post/summary_strict_receiver.md'),
        ('recv', '独立评审提示词（GPT-5.5）', 'Independent judge prompt (GPT-5.5)',
         'src_post/summary_strict_judge.md'),
    ]
    prompt_rows = ''.join(' ' + repr(row)[:-1] + ', POST_NOTE),\n' for row in strict_prompts)
    text = text.replace('EXTRA_PROMPTS = [\n', 'EXTRA_PROMPTS = [\n' + prompt_rows)
    panel.write_text(text)


if __name__ == '__main__':
    main()
