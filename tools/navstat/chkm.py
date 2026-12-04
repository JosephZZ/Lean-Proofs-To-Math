import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import asyncio
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--no-sandbox"])
        for lang in ['en','zh']:
            pg=await b.new_page(); errs=[]; pg.on('pageerror',lambda e: errs.append(str(e)))
            await pg.goto(f'file://{WORK}/site-v1/method/index.html?lang={lang}'); await pg.wait_for_timeout(1500)
            out=await pg.evaluate("()=>{const r=[];for(const k of ['suff','final','recv','map']){try{show(k)}catch(e){r.push(k+':ERR '+e);continue};const io=document.querySelector('.io');r.push(k+': '+(io?io.innerText.split('\\n').slice(-2).join(' = '):'none'))};return r}")
            print(lang, errs); [print('  ',x) for x in out]
        await b.close()
asyncio.run(main())
