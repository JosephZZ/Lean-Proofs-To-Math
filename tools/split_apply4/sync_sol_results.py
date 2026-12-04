"""Update local exposition drafts after a complete Sol receiver run."""
import json
from pathlib import Path

WORK = Path(__file__).resolve().parent.parent
RESULT = WORK / 'summarytest_nolemma/strict_sol/results.json'
THESIS = WORK.parent / 'thesis-work/PhD-Defense'
METHOD = WORK.parent / 'rh-notes/rh-graph-notes/paper-compact/method-overview'
OLD = 'The judge rated 0 of the 113 sketches sufficient, 113 partial, and 0 insufficient.'


def swap(text, old, new):
    if old not in text:
        raise ValueError(f'Missing anchor {old!r}')
    return text.replace(old, new)


def main():
    result = json.loads(RESULT.read_text())
    total = result['totals']
    assert result['generated'] == sum(total.values()) == 113 and total['unjudged'] == 0
    s, p, i = (total[k] for k in ('sufficient', 'partial', 'insufficient'))
    scores = f'{s} sufficient, {p} partial, {i} insufficient'
    zh_scores = f'{s} 个足够，{p} 个部分足够，{i} 个不足'
    sentence = f'The judge rated {s} of the 113 sketches sufficient, {p} partial, and {i} insufficient.'
    edits = {}

    paper = WORK / 'paper-iclr/main_v25.tex'
    edits[paper.with_name('main_v26.tex')] = swap(swap(paper.read_text(), OLD, sentence),
                                                'GPT-5.4 mini as the reader', 'GPT-6.2 Sol as the reader')
    chapter = THESIS / 'chapters/ch4_receiver_rh.tex'
    edits[chapter] = swap(swap(chapter.read_text(), OLD, sentence), 'GPT-5.4 mini produced', 'GPT-6.2 Sol produced')
    notes = WORK / 'paper-iclr/FACTS.md'
    edits[notes] = notes.read_text().replace('## Corrected receiver check and inventory',
                                             '## Earlier strict receiver check and inventory')
    edits[notes] += ('\n\n## GPT-6.2 Sol receiver results\n\n'
                     'GPT-6.2 Sol received the selected core ideas and target statements with tools '
                     'disabled. GPT-5.5 judged the sketches separately. ' + sentence + '\n\n'
                     'Exact requests, sketches and judgments are in summarytest_nolemma/strict_sol/.\n')
    for name in ('index.html', 'findings_tab.js', 'build_panel_details.py'):
        path = METHOD / name
        text = swap(path.read_text(), '0 sufficient, 113 partial, 0 insufficient', scores)
        text = swap(text, '0 个足够，113 个部分足够，0 个不足', zh_scores)
        text = text.replace('GPT-5.4 mini', 'GPT-6.2 Sol')
        if name == 'index.html':
            for n, old, new in zip((1, 2, 3), (0, 113, 0), (s, p, i)):
                text = swap(text, f'"s5s{n}n": "{old}"', f'"s5s{n}n": "{new}"')
            bar = ''.join(f'<div style="flex:{n};background:{color}">{n}</div>'
                          for n, color in ((s, 'var(--check)'), (p, '#a05a19'), (i, '#a23b3b')) if n)
            text = swap(text, 'data-i18a="s5bar"><div style="flex:113;background:#a05a19">113</div>',
                        'data-i18a="s5bar">' + bar)
        edits[path] = text
    thread = WORK / 'twitter/build_page.py'
    edits[thread] = swap(thread.read_text(), '0 sufficient, 113 partial and 0 insufficient',
                         f'{s} sufficient, {p} partial and {i} insufficient')
    strategy = WORK / 'twitter/STRATEGY.md'
    edits[strategy] = swap(strategy.read_text(), OLD, sentence)
    cards = WORK / 'twitter/cards/make_cards.py'
    edits[cards] = swap(cards.read_text(), '<b>0 / 113 / 0</b>', f'<b>{s} / {p} / {i}</b>')
    product = WORK / 'product/tools/docs.py'
    edits[product] = swap(product.read_text(), "WORK / 'summarytest_nolemma/strict/results.json'",
                          "WORK / 'summarytest_nolemma/strict_sol/results.json'")
    for path, text in edits.items():
        path.write_text(text)


if __name__ == '__main__':
    main()
