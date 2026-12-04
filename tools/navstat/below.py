import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import asyncio
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--no-sandbox"])
        pg=await b.new_page(viewport={'width':1500,'height':900})
        await pg.goto(f'file://{WORK}/site-v1/method/index.html?lang=en&tab=method'); await pg.wait_for_timeout(1500)
        r=await pg.evaluate("""()=>{const p=document.querySelector('.panel')||document.getElementById('panel');let out=[];let n=p;
          // walk following siblings up the tree
          while(n&&n!==document.body){let s=n.nextElementSibling;while(s){const vis=s.offsetParent!==null;out.push((s.id||'')+'.'+s.className+' vis='+vis+' :: '+s.innerText.slice(0,160).replace(/\\n/g,' / '));s=s.nextElementSibling};n=n.parentElement}
          return out}""")
        for x in r: print(x)
        await b.close()
asyncio.run(main())
