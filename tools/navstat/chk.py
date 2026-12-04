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
            t=await pg.evaluate("()=>{const s=document.getElementById('ov8h');return s? s.innerText.slice(0,160):'MISSING'}")
            t5=await pg.evaluate("()=>{const s=document.getElementById('ov5');return s? s.innerText.slice(0,120):'MISSING'}")
            print(lang, errs, '|', t.replace('\n',' / '), '|', t5.replace('\n',' / '))
        await b.close()
asyncio.run(main())
