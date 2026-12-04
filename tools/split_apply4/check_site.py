"""Exercise the local site and its offline thread in headless Chrome."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

WORK = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--graph-shot', action='store_true')
    parser.add_argument('--thread', action='store_true')
    parser.add_argument('--results', type=Path, default=WORK / 'summarytest_nolemma/strict/results.json')
    args = parser.parse_args()
    root = (WORK / 'site-v1').as_uri()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path='/usr/bin/google-chrome',
                                             args=['--no-sandbox', '--allow-file-access-from-files'])
        page = browser.new_page(viewport={'width': 1440, 'height': 960})
        errors = []
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        page.on('requestfailed', lambda request: errors.append(f'{request.url} {request.failure}'))
        if args.thread:
            page.context.set_offline(True)
            page.goto((WORK / 'twitter/thread_standalone.html').as_uri())
            image_sizes = page.locator('img').evaluate_all("""els => Promise.all(els.map(async img => {
                img.loading = 'eager'; await img.decode(); return img.naturalWidth;
            }))""")
            assert len(image_sizes) == 11 and min(image_sizes) > 0
            assert page.locator('article.post:not(.alt)').count() == 9
            assert not errors, errors
            print('Standalone thread: 9 posts, 11 decodable embedded images')
            return
        for lang, phrase in [('en', 'Can the reader sketch the proof?'), ('zh', '接收者能写出证明梗概吗？')]:
            page.goto(f'{root}/method/index.html?lang={lang}')
            page.locator('#st3 h2').wait_for(state='attached')
            assert page.locator('#st3 h2').inner_text() == phrase
            assert page.locator('#st3 .ovstats .ovstat').count() == 3
            assert page.locator(f'img[src="story_teaser_strict_{lang}.svg"]').evaluate(
                'async img => {await img.decode(); return img.naturalWidth > 0;}')
        page.goto(f'{root}/method/results.html?lang=en')
        totals = json.loads(args.results.read_text())['totals']
        expected = ', '.join(f'{totals[label]} {label}' for label in ('sufficient', 'partial', 'insufficient'))
        assert expected in page.locator('body').inner_text()
        page.goto(f'{root}/reader.html?lang=en&view=graph&unit=U0')
        page.locator('.corecap').wait_for(state='attached')
        assert 'theorem statement' in page.locator('.corecap').first.text_content()
        if args.graph_shot:
            page.get_by_role('button', name='Radial', exact=True).click()
            page.wait_for_function("document.querySelectorAll('svg circle').length > 50")
            page.screenshot(path=str(WORK / 'twitter/shots/explanation_graph.png'),
                            animations='disabled')
        assert not errors, errors
        print('Method overview and results load, English and Chinese receiver copy match, graph core idea renders')


if __name__ == '__main__':
    main()
