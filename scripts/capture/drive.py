"""Drive a real interactive Claude Code session in a pty and save what the screen shows.

usage: uv run --with pyte python -I drive.py OUT_DIR CWD "PROMPT 1|||PROMPT 2" [claude args...]

Each turn's screen is saved as OUT_DIR/turn-N.json (cells with colours) and .txt.
render.py turns a saved screen into a PNG. Nothing on the screen is edited.

It answers permission prompts itself, but only for the short list in ALLOWED, with no
paths outside the project; anything else stops the run. The agent's tests still run
with your permissions, so use a throwaway project, ideally in a container or VM.
"""

import fcntl
import json
import os
import pty
import re
import select
import signal
import struct
import sys
import termios
import time

import pyte

COLS, ROWS = 104, 64
out_dir, cwd, prompt, *claude_args = sys.argv[1:]
os.makedirs(out_dir, exist_ok=True)


class Screen(pyte.Screen):
    def write_process_input(self, data):  # answer terminal queries (DA, DSR)
        os.write(fd, data.encode())


screen = Screen(COLS, ROWS)
stream = pyte.ByteStream(screen)

pid, fd = pty.fork()
if pid == 0:
    os.chdir(cwd)
    venv = os.environ.pop("VIRTUAL_ENV", None)  # uv's env for pyte must not reach the tests
    if venv:
        os.environ["PATH"] = os.pathsep.join(
            x for x in os.environ["PATH"].split(os.pathsep) if not x.startswith(venv)
        )
    env = dict(
        os.environ, TERM="xterm-256color", COLORTERM="truecolor", COLUMNS=str(COLS), LINES=str(ROWS)
    )
    os.execvpe("claude", ["claude", *claude_args], env)
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
log = open(os.path.join(out_dir, "log.txt"), "w")
last_out = time.time()
frame_no = 0


def text():
    return "\n".join(screen.display)


def pump(seconds):
    global last_out
    end = time.time() + seconds
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.1)
        if r:
            try:
                data = os.read(fd, 65536)
            except OSError:
                return False
            if not data:
                return False
            stream.feed(data)
            last_out = time.time()
    return True


def snap(name):
    rows = []
    for y in range(ROWS):
        line = screen.buffer[y]
        rows.append(
            [
                [c.data, c.fg, c.bg, c.bold, c.italics, c.reverse, c.underscore]
                for c in (line[x] for x in range(COLS))
            ]
        )
    with open(os.path.join(out_dir, f"{name}.json"), "w") as f:
        json.dump({"cols": COLS, "rows": rows}, f)
    with open(os.path.join(out_dir, f"{name}.txt"), "w") as f:
        f.write(text())


def send(s):
    for ch in s:
        os.write(fd, ch.encode())
        time.sleep(0.01)


def approve_prompts():
    t = text()
    if "trust this folder" in t.lower() or "trust the files" in t.lower():
        log.write("approved: folder trust\n")
        if "❯ No" in t:
            send("\x1b[B")
            pump(0.5)
        send("\r")
        pump(2)
        return True
    if "Do you want to make this edit" in t:
        # acceptEdits already covers files inside the project: a prompt means outside it
        refuse(t)
    if "Do you want to proceed?" in t:
        lines = t.splitlines()
        rules = [i for i, ln in enumerate(lines) if ln.strip().startswith("╌")]
        cmd = (
            " ".join(ln.strip().lstrip("│").strip() for ln in lines[rules[0] + 1 : rules[1]])
            if len(rules) >= 2
            else ""
        )
        parts = [x.strip() for x in re.split(r"&&|\|\||;|\|", cmd) if x.strip()]
        if not parts or not all(allowed(x) for x in parts) or FORBIDDEN.search(cmd):
            refuse(t)
        log.write("approved: " + cmd + "\n")
        send("\r")
        pump(2)
        return True
    return False


# Commands the session may run when Claude Code asks. Running tests runs code the agent
# wrote, so this narrows what a confused agent can reach; it is no sandbox.
ALLOWED = (
    ".venv/bin/python -m pytest",
    "git status",
    "git diff",
    "git ls-files",
    "git stash push",
    "git stash pop",
    "cat",
    "ls",
    "head",
    "tail",
    "grep",
)
# expansion and substitution, background &, inline code, paths outside the project,
# network, deletion
FORBIDDEN = re.compile(
    r"\$|`|<\(|(?<![&>])&(?!&)|\s-c\b|(?:^|[\s=<>])[/~]|\.\.|\brm\b|curl|wget|sudo|\bgit\s+-"
)


def allowed(part):
    return any(part == a or part.startswith(a + " ") for a in ALLOWED)


def refuse(screen_text):
    log.write("REFUSED prompt:\n" + screen_text + "\n")
    raise SystemExit("unexpected permission prompt; aborting")


def wait(pattern, timeout, idle=4.0, turn=False):
    """Wait until PATTERN is on screen and output has been quiet for IDLE seconds."""
    global frame_no
    end = started = time.time()
    end += timeout
    next_frame = time.time() + 3
    while time.time() < end:
        if not pump(0.5):
            break
        approve_prompts()
        if time.time() > next_frame:
            frame_no += 1
            snap(f"frame-{frame_no:03d}")
            next_frame = time.time() + 3
        busy = turn and ("esc to interrupt" in text() or time.time() - started < 10)
        if not busy and re.search(pattern, text()) and time.time() - last_out > idle:
            return True
    log.write(f"timeout waiting for {pattern!r}\n")
    return False


try:
    wait(r"❯|>\s", 40, idle=2)
    snap("start")
    if not prompt:  # just the opening screen, the band included
        pump(6)
        snap("turn-0")
    for i, p in enumerate(prompt.split("|||") if prompt else [], 1):
        send(p.strip())
        pump(1)
        send("\r")
        ok = wait(r"❯", 420, idle=6, turn=True)
        send("\x0c")
        pump(3)
        snap(f"turn-{i}")
        log.write(f"turn {i} ok={ok}\n")
finally:
    try:
        send("\x03")
        pump(0.5)
        send("\x03")
        pump(1)
    finally:
        os.kill(pid, signal.SIGTERM)
        log.close()
