"""Draw the picture shown when a listing's page is shared. Run after adding or renaming a listing.

Needs Chrome or Edge. Draws only missing cards, or the ids given: python cards.py [ID ...]
"""
import base64
import concurrent.futures
import html
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

import build

OUT = build.ROOT / "assets" / "cards"
BROWSERS = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
STYLE = """body{margin:0;width:1200px;height:630px;background:#ffc61a;color:#15120f;position:relative;overflow:hidden;font-family:Archivo}
.disc{position:absolute;width:740px;left:692px;top:-55px}
div{position:absolute;left:64px;top:64px;width:590px;height:420px;display:flex;flex-direction:column;justify-content:center}
h1{margin:0;font-size:104px;line-height:1;font-weight:850;font-stretch:88%;text-wrap:balance}
div p{margin:22px 0 0;font-size:34px;font-weight:600}
body>p{position:absolute;left:64px;bottom:56px;margin:0;font-size:36px;font-weight:700}"""
# Shrink a long name until it fits beside the record.
FIT = """const h=document.querySelector('h1');document.fonts.load('850 50px Archivo').then(()=>{
for(let s=104;s>40&&(h.offsetHeight>310||h.scrollWidth>590);s-=2)h.style.fontSize=s+'px'})"""


def draw(browser, font, entry, kind):
    size = 36 if len(entry["id"]) < 30 else 30
    page = (f'<!DOCTYPE html><meta charset="utf-8"><style>@font-face{{font-family:Archivo;src:url(data:font/woff2;base64,{font});'
            f'font-weight:400 900;font-stretch:75% 125%}}{STYLE}</style>{build.disc()}'
            f'<div><h1>{html.escape(entry["name"])}</h1><p>{build.KINDS[kind][0]}</p></div>'
            f'<p style="font-size:{size}px">dnb.show/{entry["id"]}</p><script>{FIT}</script>')
    # Chrome can still be closing when the folder is removed.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        source, shot = pathlib.Path(folder, "card.html"), pathlib.Path(folder, "card.png")
        source.write_text(page, "utf8")
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--window-size=1200,630",
                        "--virtual-time-budget=3000", f"--user-data-dir={folder}/profile", f"--screenshot={shot}", source.as_uri()],
                       capture_output=True, timeout=60)
        shutil.copyfile(shot, OUT / f'{entry["id"]}.png')
    print("drew", entry["id"], flush=True)


def main():
    browser = next((b for b in BROWSERS if os.path.exists(b)), None) or shutil.which("google-chrome") or shutil.which("chromium")
    if not browser:
        raise SystemExit("Chrome or Edge is needed to draw cards.")
    wanted, jobs = set(sys.argv[1:]), []
    for kind in build.KINDS:
        for entry in json.loads((build.ROOT / "data" / f"{kind}.json").read_text("utf8")):
            if entry["id"] in wanted or not wanted and not (OUT / f'{entry["id"]}.png').exists():
                jobs.append((entry, kind))
    OUT.mkdir(exist_ok=True)
    font = base64.b64encode((build.ROOT / "assets" / "fonts" / "archivo.woff2").read_bytes()).decode()
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for job in [pool.submit(draw, browser, font, *job) for job in jobs]:
            job.result()


if __name__ == "__main__":
    main()
