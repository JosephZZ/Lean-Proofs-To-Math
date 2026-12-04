import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import asyncio, ast, re
from playwright.async_api import async_playwright
src=open(f'{WORK}/twitter/sync_v30.py').read(); i=src.index('T = ['); j=src.index('\n]\n',i)+2
T=ast.literal_eval(src[i+4:j])
norm=lambda x: re.sub(r'\s+',' ',x.replace('*','')).strip()
async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--no-sandbox"])
        pg=await b.new_page(); await pg.goto(f'file://{WORK}/site-v1/method/index.html?lang=en'); await pg.wait_for_timeout(1500)
        secs=await pg.evaluate("()=>[...document.querySelectorAll('section.ovs')].map(s=>({id:s.id,h:(s.querySelector('h2')||{}).innerText,t:[...s.querySelectorAll('p.ovsub')].map(p=>p.innerText).join(' '),img:(s.querySelector('img')||{}).src}))")
        print(len(secs),'sections')
        for k,s in enumerate(secs):
            ok = k<len(T) and norm(s['t'])==norm(T[k][1])
            print(s['id'], ok, s['h'], '|', s['img'].split('/')[-1])
        await b.close()
asyncio.run(main())
