"""Draws the picture shown when someone shares a link to falsifiable.

    npm pack @fontsource/archivo @fontsource/jetbrains-mono    (unpack into FONTS/NAME)
    uv run --with pillow scripts/social.py FONTS

Writes docs/images/social-preview.png, 1280 x 640. GitHub takes it only by hand:
Settings > General > Social preview. Needs Google Chrome.
"""

import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/images/social-preview.png"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
WIDTH, HEIGHT = 1280, 640


def font(folder: Path, name: str, weight: int) -> str:
    file = folder / name / "files" / f"{name}-latin-{weight}-normal.woff2"
    if not file.exists():
        raise SystemExit(f"Font not found: {file}")
    source = file.resolve().as_uri()
    return f"@font-face{{font-family:'{name}';font-weight:{weight};src:url('{source}')}}"


PAGE = """<!doctype html><meta charset="utf-8"><style>FONTS
*{box-sizing:border-box;margin:0}
body{width:1280px;height:640px;overflow:hidden;position:relative;color:#f2f5ec;background:
 radial-gradient(560px 330px at 80% 24%,rgb(255 122 107/.13),transparent 70%),
 radial-gradient(600px 380px at 82% 74%,rgb(182 255 74/.15),transparent 70%),#0a0c0b}
body:before{content:"";position:absolute;inset:0;background:
 linear-gradient(#ffffff09 1px,transparent 1px) 0 0/40px 40px,
 linear-gradient(90deg,#ffffff09 1px,transparent 1px) 0 0/40px 40px}
.words{position:absolute;left:72px;top:80px;width:600px}
.words svg{width:112px;height:112px;display:block}
.name{font:800 90px/1 archivo;letter-spacing:-.045em;margin:26px 0 0 -4px}
h1{font:800 45px/1.16 archivo;letter-spacing:-.025em;margin-top:30px}
.red{color:#ff7a6b}.green{color:#b6ff4a}
p{font:500 23px/1.5 jetbrains-mono;color:#a9b2a6;margin-top:30px}
.runs{position:absolute;left:724px;top:88px;width:484px}
.when{font:500 23px/1 jetbrains-mono;color:#a9b2a6;margin-bottom:14px}
.run{display:flex;align-items:center;gap:24px;height:124px;padding:0 26px;border-radius:22px;
 border:4px solid;background:#0d110f;font:800 45px/1 archivo;letter-spacing:-.02em}
.run svg{width:66px;height:66px;flex:none}
.run small{display:block;font:500 21px/1 jetbrains-mono;letter-spacing:0;color:#a9b2a6;
 margin-bottom:12px}
.bad{border-color:#ff7a6b;color:#ff7a6b}
.good{border-color:#b6ff4a;color:#b6ff4a;box-shadow:0 0 44px rgb(182 255 74/.22)}
.after{margin-top:30px}
.verdict{margin-top:28px;height:72px;border-radius:18px;background:#b6ff4a;color:#0a0c0b;
 font:800 37px/72px archivo;letter-spacing:-.02em;text-align:center}
</style>
<div class="words">
 LOGO
 <div class="name">falsifiable</div>
 <h1><span class="red">Red before,</span> <span class="green">green after,</span><br>
 or it doesn't count.</h1>
 <p>Proves the tests your AI agent<br>wrote really test its change.</p>
</div>
<div class="runs">
 <div class="when">before the change</div>
 <div class="run bad">
  <svg viewBox="0 0 66 66" fill="none" stroke="#ff7a6b" stroke-width="7" stroke-linecap="round">
   <circle cx="33" cy="33" r="28"/><path d="M23 23l20 20M43 23L23 43"/></svg>
  <div><small>test_parse_empty</small>failed</div></div>
 <div class="when after">after the change</div>
 <div class="run good">
  <svg viewBox="0 0 66 66" fill="none" stroke-linecap="round" stroke-linejoin="round">
   <circle cx="33" cy="33" r="31" fill="#b6ff4a"/>
   <path d="M20 34l10 10 17-20" stroke="#0a0c0b" stroke-width="7"/></svg>
  <div><small>test_parse_empty</small>passed</div></div>
 <div class="verdict">proven</div>
</div>"""


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    folder = Path(sys.argv[1])
    fonts = font(folder, "archivo", 800) + font(folder, "jetbrains-mono", 500)
    logo = (ROOT / "docs/images/logo.svg").read_text()
    with tempfile.TemporaryDirectory() as name:
        page, shot = Path(name, "page.html"), Path(name, "shot.png")
        page.write_text(PAGE.replace("FONTS", fonts).replace("LOGO", logo))
        chrome = subprocess.Popen(
            [
                CHROME,
                "--headless=new",
                f"--user-data-dir={name}/chrome",
                "--no-first-run",
                "--allow-file-access-from-files",
                "--hide-scrollbars",
                "--host-resolver-rules=MAP * ~NOTFOUND",
                "--force-device-scale-factor=2",
                f"--window-size={WIDTH},{HEIGHT + 200}",
                f"--screenshot={shot}",
                page.as_uri(),
            ],
            stderr=subprocess.DEVNULL,
        )
        try:
            end = time.monotonic() + 30
            while not (shot.exists() and shot.stat().st_size) and time.monotonic() < end:
                time.sleep(0.2)
            time.sleep(1)  # Until it's all written.
        finally:
            chrome.terminate()  # It can stay open after its work is done.
            chrome.wait()
        time.sleep(0.5)
        picture = Image.open(shot).convert("RGB").crop((0, 0, WIDTH * 2, HEIGHT * 2))
    picture.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS).save(OUT, optimize=True)
    print(f"{OUT.relative_to(ROOT)}: {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
