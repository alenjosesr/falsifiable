#!/bin/sh
# Rebuild the README's Claude Code screens from a real session on a throwaway project.
# Uses a little model usage. The agent's tests run with your permissions: run it
# in a container or VM if you can. Output: <work>/shots/turn-1.png and turn-2.png.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
work=${1:-$(mktemp -d)}
proj="$work/invoice"
mkdir -p "$proj/invoice" "$proj/tests"
cd "$proj"
: > invoice/__init__.py
cat > invoice/totals.py <<'PY'
def apply_discount(price: float, percent: float) -> float:
    """Price after a percentage discount."""
    return round(price - price * percent / 100, 2)


def total(prices: list[float], percent: float = 0) -> float:
    """Sum of the prices after the discount."""
    return round(sum(apply_discount(p, percent) for p in prices), 2)
PY
cat > tests/test_totals.py <<'PY'
from invoice.totals import apply_discount, total


def test_no_discount():
    assert apply_discount(80.0, 0) == 80.0


def test_total_sums_prices():
    assert total([10.0, 5.5]) == 15.5
PY
printf '[project]\nname = "invoice"\nversion = "0.1.0"\n\n[tool.pytest.ini_options]\ntestpaths = ["tests"]\n' > pyproject.toml
printf 'Run the tests with `.venv/bin/python -m pytest -q`.\n' > CLAUDE.md
printf '.venv/\n__pycache__/\n' > .gitignore
uv venv -q .venv && uv pip install -q -p .venv/bin/python pytest
git init -q && git add -A && git -c user.email=demo@example.com -c user.name=demo commit -qm "invoice totals"
"$root/bin/falsifiable" trust

uv run -q --with pyte python -I "$here/drive.py" "$work/shots" "$proj" \
  "apply_discount returns a negative price when the discount is over 100%. Clamp it at zero. Keep it small: just add one test that a 10% discount still works.|||ok, add the clamp test" \
  --setting-sources project,local --plugin-dir "$root" --permission-mode acceptEdits \
  --allowedTools Read Glob Grep "Bash(.venv/bin/python -m pytest:*)" \
  "Bash(git ls-files:*)" "Bash(git diff:*)" "Bash(git status:*)"
for n in 1 2; do
  python3 -I "$here/render.py" "$work/shots/turn-$n.json" "$work/shots/turn-$n.png" --title "~/invoice — claude"
done
echo "screens in $work/shots (crop with render.py --from/--to)"
