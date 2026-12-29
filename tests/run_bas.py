#!/usr/bin/env python3
"""Run PicoMite BASIC programs on the Fruit Jam over its serial console (carnot rig) and capture their output.

Each program is loaded with AUTOSAVE (its text pasted, then Ctrl-Z), RUN, and its output captured until the prompt
comes back or the timeout (then Ctrl-C). Results go to --out (one .log per program, and summary.json).

    tests/run_bas.py --alloc-id <id> --out /tmp/bas [--timeout 60] file.bas ...

Needs $CARNOT_HOME (default ~/work/carnot).
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

CARNOT = Path(os.environ.get("CARNOT_HOME", Path.home() / "work" / "carnot"))
sys.path.insert(0, str(CARNOT / "target_manager/src"))
import serial_client  # noqa: E402

PROMPT = r"\n(\x1b\[[0-9;?]*[A-Za-z])*> $"  # (the prompt at the end of the log, nothing after it)


def tm_addr(alloc: str) -> str:
    import subprocess
    out = subprocess.run([sys.executable, str(CARNOT / "lab_manager/src/lab_client.py"), "grant", alloc],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)["tm_addr"]


class Console:
    def __init__(self, host):
        self.c = serial_client.Client(host, 8900)

    def mark(self):
        self.sid = self.c.attach()["session"]

    def expect(self, patterns, timeout, send=None):
        r = self.c.expect(self.sid, patterns, timeout, send)
        return r.get("outcome") == "match", r

    def log_since(self, pos):
        return self.c.read_log(pos)

    def end(self):
        r = self.c.read_log(0)
        return r.get("end", r.get("next", 0))


def norm(line: str) -> str:
    return "".join(line.split()).lower()


def load(con: Console, text: str) -> tuple[bool, str]:
    """AUTOSAVE N the program (no echo: AUTOSAVE's echo to the console and the screen can't keep up with a paste,
    and characters are lost), then LIST ALL it and check every line is there (LIST cuts lines at 80 columns).
    Returns (ok, detail)."""
    con.mark()
    con.expect([PROMPT], 5, send="")  # a clean prompt first
    con.mark()
    con.c.send_line("autosave n")
    time.sleep(0.3)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x1a", "").replace("\x00", "").rstrip("\n").split("\n")
    data = "".join(l + "\r\n" for l in lines)
    for i in range(0, len(data), 256):
        con.c.send_raw(data[i:i + 256])
        time.sleep(0.09)
    time.sleep(0.5)
    con.c.send_raw("\x1a")
    ok, r = con.expect([r"Saved \d+ bytes", r"\n(\[\d+\] )?[^\n]*Error ?:[^\n]*\n"], 60)
    if not ok or "Saved" not in (r.get("match") or ""):
        return False, json.dumps({k: (v[-300:] if isinstance(v, str) else v) for k, v in r.items()})
    saved = r.get("match")
    con.expect([PROMPT], 5)
    con.mark()
    ok, r = con.expect([PROMPT], 180, send="list all")
    # LIST ALL wraps long lines at the console's width, spells some keywords its own way (MM.ErrNo as MM.Errno) and
    # spaces some statements its own way ("CASE ELSE: x" as "Case Else : x"): so each line, lower-cased and without
    # white space, is looked for in the whole listing likewise flattened.
    listing = norm(r.get("before", "").replace("\r", "").replace("\n", ""))
    missing = [l for l in lines if norm(l) and norm(l) not in listing]
    if missing:  # (lower-cased)
        return False, f"{len(missing)} lines not in LIST ALL, e.g. {missing[0][:80]!r}"
    return True, saved


def run(con: Console, timeout: float, feed: list[str] | None = None) -> tuple[str, str]:
    """RUN it; returns (status, output): status 'ended', 'error' or 'timeout'. feed: text to type while it runs, one
    item every 3 s (the last one repeated), for programs that wait for a key or a menu choice."""
    con.mark()
    t_end = time.time() + timeout
    out = ""
    ok, r = con.expect([PROMPT], 3 if feed else timeout, send="run")
    out += r.get("before", "") + (r.get("match") or "")
    i = 0
    while not ok and feed and time.time() < t_end:
        con.c.send_raw(feed[min(i, len(feed) - 1)])
        i += 1
        ok, r = con.expect([PROMPT], 3)
        out += r.get("before", "") + (r.get("match") or "")
    if not ok:
        con.c.send_raw("\x03")
        ok2, r2 = con.expect([PROMPT], 10)
        out += "\n[CTRL-C]\n" + r2.get("before", "") + (r2.get("match") or "")
        if not ok2:
            con.c.send_raw("\x03")
            time.sleep(1)
        return "timeout", out
    status = "error" if re.search(r"(^|\n)(\[\d+\] [^\n]*\n)?Error ?:", out) else "ended"
    return status, out


def put_files(con: Console, pairs: list[str]) -> bool:
    """Write text files to the board: each 'local=dest' (dest e.g. A:/lib.bas) by a generated BASIC program that
    PRINTs the file's lines to it."""
    prog = []
    for pair in pairs:
        local, dest = pair.split("=", 1)
        prog.append(f'Open "{dest}" For Output As #1')
        for line in Path(local).read_text(errors="replace").replace("\x00", "").replace("\r\n", "\n").rstrip("\n").split("\n"):
            parts = line.split('"')
            expr = '+Chr$(34)+'.join(f'"{x}"' for x in parts)
            prog.append(f"Print #1, {expr}")
        prog.append("Close #1")
        prog.append(f'Print "wrote {dest}"')
    ok, detail = load(con, "\n".join(prog))
    if not ok:
        print(f"put: load failed: {detail}")
        return False
    status, out = run(con, 120)
    print(f"put: {status}: " + " ".join(re.findall(r"wrote \S+", out)))
    return status == "ended"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--alloc-id", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--timeout", type=float, default=60)
    p.add_argument("--feed", action="append", help="text to type while it runs (repeatable; \\r for Enter)")
    p.add_argument("--put", action="append", default=[], help="local=dest: write a file to the board first")
    p.add_argument("files", nargs="*")
    a = p.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    con = Console(tm_addr(a.alloc_id))
    if a.put and not put_files(con, a.put):
        return 1
    summary = {}
    sp = out / "summary.json"
    if sp.exists():
        summary = json.loads(sp.read_text())
    for f in a.files:
        name = Path(f).name
        text = Path(f).read_text(errors="replace")
        ok, detail = load(con, text)
        if not ok:
            status, output = "load-failed", detail
        else:
            feed = [f.encode().decode("unicode_escape") for f in a.feed] if a.feed else None
            status, output = run(con, a.timeout, feed)
        fails = len(re.findall(r"\bFAIL", output))
        passes = len(re.findall(r"\bPASS", output))
        summary[name] = {"status": status, "fail_words": fails, "pass_words": passes}
        (out / (name + ".log")).write_text(output)
        print(f"{name:32s} {status:12s} PASS={passes:<4d} FAIL={fails}", flush=True)
        sp.write_text(json.dumps(summary, indent=1))
        # a program can leave the screen in another mode, sound playing, or pins set: start each from a clean state
        con.mark()
        con.expect([PROMPT], 15, send="play stop:mode 1:cls")
    return 0


if __name__ == "__main__":
    sys.exit(main())
