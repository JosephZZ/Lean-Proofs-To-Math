"""Backups before any edit (split_apply2). Stores via the sqlite backup API, holding dispatch.lock."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO, WORK  # machine paths: py/rhpaths.py
import sys, shutil, sqlite3, os, fcntl
B = f'{WORK}/split_apply2/backup'
REPO = str(REPO); RW = str(WORK)
UNITS = {'U0.3.3.3.1.3.1.1': 'TR2', 'U0.5.3.1.7.1': 'TR3', 'U0.4.1.1.1': 'TR2', 'U0.4.1.1.1.5.4': 'TR3',
         'U0.5.1.3.2.1': 'TR2', 'U0.5.1.3.2.2.2.2.3': 'TR2', 'U0.5.4.1.1.1.1': 'TR3'}
for run in ('TR2', 'TR3'):
    os.makedirs(f'{B}/{run}', exist_ok=True)
    with open(f'{REPO}/runs/{run}/dispatch.lock', 'a') as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        src = sqlite3.connect(f'{REPO}/runs/{run}/store.sqlite'); dst = sqlite3.connect(f'{B}/{run}/store.sqlite')
        src.backup(dst); dst.close(); src.close()
        for u in UNITS:
            d = f'{REPO}/runs/{run}/units/{u}'
            if os.path.isdir(d):
                os.makedirs(f'{B}/{run}/units/{u}', exist_ok=True)
                for f in ('state.json', 'paper.md', 'appendix.json'):
                    if os.path.exists(f'{d}/{f}'): shutil.copy2(f'{d}/{f}', f'{B}/{run}/units/{u}/{f}')
        fcntl.flock(fh, fcntl.LOCK_UN)
W = f'{B}/rh-work'
def cp(rel):
    s = f'{RW}/{rel}'; d = f'{W}/{rel}'
    os.makedirs(os.path.dirname(d), exist_ok=True)
    (shutil.copytree(s, d, dirs_exist_ok=True) if os.path.isdir(s) else shutil.copy2(s, d))
for rel in ['reader/cards', 'reader/manifest.json', 'reader/app/reader.html', 'reader/app/core_zh.json', 'reader/app/build_reader.py',
            'reader/app/reader.js', 'reader/app/reader.css', 'longpaper/long_paper.md', 'longpaper/long_paper.html', 'longpaper/labels.json',
            'longpaper/unresolved.md', 'site-v1/index.html', 'site-v1/long_paper.html', 'site-v1/reader.html', 'site-v1/site_report.json',
            'site-v1.tar.gz', 'artifacts/SUMMARY.md', 'artifacts/summary_data.json'] + [f'artifacts/{u}' for u in UNITS]:
    cp(rel)
print('ok')
