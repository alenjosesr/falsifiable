"""Screenshots of the board for the README, from a fixed demo receipt set.

    uv run python scripts/board_shots.py

needs Google Chrome (or CHROME=/path/to/chrome). Writes
docs/images/screens/board-dark.png and board-light.png, plus the PNG logos.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from demo_receipts import receipts  # noqa: E402

from falsifiable import board  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "docs" / "images"
NOW = 1_797_000_000.0  # fixed, so the screenshots only change when the board does
CHROME = (
    os.environ.get("CHROME")
    or shutil.which("google-chrome")
    or ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
)


def shoot(url: str, out: Path, width: int, height: int, scheme: int, scale: int = 2) -> None:
    subprocess.run(
        [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
         f"--blink-settings=preferredColorScheme={scheme}", f"--force-device-scale-factor={scale}",
         "--default-background-color=00000000", f"--window-size={width},{height}",
         f"--screenshot={out}", url],
        check=True, capture_output=True,
    )  # fmt: skip
    print(f"wrote {out.relative_to(ROOT)}")


def main() -> None:
    (IMAGES / "screens").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "board.html"
        page.write_text(board.render(receipts(NOW), "acme-api", NOW))
        for name, scheme in (("dark", 0), ("light", 1)):
            shoot(page.as_uri(), IMAGES / "screens" / f"board-{name}.png", 1200, 860, scheme)
    shutil.copy(ROOT / "src" / "falsifiable" / "assets" / "logo.svg", IMAGES / "logo.svg")
    logo = (IMAGES / "logo.svg").as_uri()
    shoot(logo, IMAGES / "logo-128.png", 128, 128, 0, scale=1)
    shoot(logo, ROOT / ".claude-plugin" / "icon.png", 512, 512, 0, scale=1)


if __name__ == "__main__":
    main()
