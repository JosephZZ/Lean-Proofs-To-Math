import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import asyncio
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--no-sandbox"])
        pg=await b.new_page(viewport={'width':1600,'height':900},device_scale_factor=1)
        await pg.goto(f'file://{WORK}/site-v1/reader.html?lang=en#U0'); await pg.wait_for_timeout(2500)
        await pg.evaluate("()=>{const t=document.getElementById('tiershow');if(t&&!t.checked)t.click();const n=document.getElementById('nrshow');if(n&&n.checked)n.click();}"); await pg.wait_for_timeout(1200)
        await pg.screenshot(path='tier.png', clip={'x':0,'y':50,'width':950,'height':850})
        await b.close()
asyncio.run(main())
