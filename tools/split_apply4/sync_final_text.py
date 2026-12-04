"""Carry the final receiver result and inventory into the local deliverables."""
import importlib.util
import json
from pathlib import Path
import re

WORK = Path(__file__).resolve().parent.parent
STRICT = WORK / 'summarytest_nolemma/strict'
THESIS = WORK.parent / 'thesis-work/PhD-Defense'
METHOD = WORK.parent / 'Lean-Proofs-To-Human-Language'


def replace(path, old, new):
    text = path.read_text()
    assert old in text, (path, old)
    path.write_text(text.replace(old, new))


def main():
    result = json.loads((STRICT / 'results.json').read_text())
    totals = result['totals']
    assert result['generated'] == sum(totals.values()) == 113 and totals['unjudged'] == 0
    counts = [totals[k] for k in ('sufficient', 'partial', 'insufficient')]
    line = ('The judge rated ' + str(counts[0]) + ' of the 113 sketches sufficient, ' +
            str(counts[1]) + ' partial, and ' + str(counts[2]) + ' insufficient.')
    replace(WORK / 'paper-iclr/main_v25.tex', 'STRICTRECEIVERRESULT', line)
    replace(THESIS / 'chapters/ch4_receiver_rh.tex', 'STRICTRECEIVERRESULT', line)
    for path in (WORK / 'paper-iclr/main_v25.tex', THESIS / 'chapters/ch4_receiver_rh.tex'):
        text = path.read_text().replace('346,002', '346,084').replace('346,085', '346,084')
        path.write_text(text.replace('192,983', '193,105'))

    twitter = WORK / 'twitter/build_page.py'
    replace(twitter, 'A separate judge checks where the sketch still needs a substantive step.',
            'A separate judge found ' + str(counts[0]) + ' sufficient, ' +
            str(counts[1]) + ' partial and ' + str(counts[2]) + ' insufficient sketches out of 113.')
    replace(WORK / 'twitter/STRATEGY.md', 'A separate judge checked for substantive gaps.',
            'A separate judge checked for substantive gaps. ' + line)
    replace(WORK / 'twitter/cards/make_cards.py',
            '<b>113</b><span>summaries evaluated for proof-sketch sufficiency</span>',
            f'<b>{counts[0]} / {counts[1]} / {counts[2]}</b><span>sufficient / partial / insufficient sketches</span>')

    facts = WORK / 'paper-iclr/FACTS.md'
    text = facts.read_text()
    text = re.sub(r'^- Summary-only receiver check .*?\[verified\]$',
                  '- Historical library-assisted receiver check: 113 sufficient. This was the condition '
                  'reported before the corrected receiver experiment. Earlier results and split histories '
                  'are retained in artifacts/SUMMARY.md and summarytest_nolemma/.', text, flags=re.M)
    text = text.replace('Summary-only receiver check (artifacts/SUMMARY.md, split_apply3/CHANGES.md)', 'Historical receiver check with dependency material (artifacts/SUMMARY.md, split_apply3/CHANGES.md)')
    text = text.replace('receiver check: "for all 113 theorems, a reader model rebuilds the proof sketch from the summary alone" plus at most one method sentence (when the reader gets stuck, the missing concept or detail is added and the check is repeated).', 'receiver check: state the corrected protocol and the measured verdicts below.')
    text = text.replace('receiver check 113/113 from the summary alone.', 'receiver check as specified below.')
    text += ('\n\n## Corrected receiver check and inventory\n\n'
             '- The receiver sees only the selected core idea and precise target statement with tools disabled. '
             'GPT-5.4 mini generated the sketches. GPT-5.5 judged the frozen sketches separately against '
             'the reference proof. ' + line + '\n'
             '- Earlier results used additional dependency context. See '
             'summarytest_nolemma/strict/REPORT.md for the protocol audit and per-unit results.\n'
             '- The final appendix has 83 named propositions (80 appendix and 3 in-section), 614 lemmas, '
             '870 cited results and 287 definitions, from named/NAMED_COUNTS.json. This supersedes the '
             '62/633/872 inventory above.\n')
    facts.write_text(text)

    spec = importlib.util.spec_from_file_location('receiver', STRICT / 'run.py')
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    for stem, text in [('receiver', runner.RECEIVER_INSTRUCTIONS), ('judge', runner.JUDGE_INSTRUCTIONS)]:
        (METHOD / 'prompts' / f'summary_only_{stem}.md').write_text(text + '\n')
    md = METHOD / 'METHOD.md'
    text = md.read_text()
    anchor = '#### 3.2.3'
    section = ('\n**独立的总结充分性检验。** 接收者只拿到单元的核心思路和目标定理的精确命题，'
               '在禁用工具的新会话中写出证明梗概。独立评审在梗概保存后对照参考证明，判断是否还有实质缺口。'
               '这是对总结传达证明路线的检验。下面的初步证明阶段有自己的输入和用途。'
               '提示词见 [接收者](prompts/summary_only_receiver.md) 和 [评审](prompts/summary_only_judge.md)。\n')
    idx = text.index('\n', text.index(anchor)) if anchor in text else -1
    if idx >= 0:
        text = text[:idx+1] + section + text[idx+1:]
    else:
        text += '\n## 总结充分性检验\n' + section
    md.write_text(text)


if __name__ == '__main__':
    main()
