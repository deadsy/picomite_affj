#!/usr/bin/env python3
"""Run the MMBasic conformance suite (https://github.com/UKTailwind/mmbasic-conformance) on the Fruit Jam in the
carnot lab.

The suite is fetched at the pinned commit into dl/, copied to build/conformance/ (results land there, in
build/conformance/results/affj_<time>/), and given:
  - stations/affj.toml (tests/conformance/affj.toml), with the lab's power cycle as its reset command;
  - suite.toml and borrowed.toml roots pointing at src/picomite (the patched tree the firmware is built from);
  - tests/conformance/xfail.toml's entries added to the suite's own;
  - a pyserial stand-in that reaches the console through carnot's serial service (carnot_serial.py).

    tests/conformance/run.py --alloc-id ID [mmct run options: --only a,b --skip a,b --tier core,cap --no-restart]

The board must already run the firmware (scripts/flash_uf2.py). Exit status is mmct.py's: 0 green, 1 red, 2 setup.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

SUITE_URL = "https://github.com/UKTailwind/mmbasic-conformance"
SUITE_REV = "d585d00fe4608a998222f7e78dca45c6a375a07c"   # 2026-12-30 "Checks for ten faults of 30 December 2026"

HERE = Path(__file__).resolve().parent
TOP = HERE.parents[1]
CARNOT = Path(os.environ.get("CARNOT_HOME", Path.home() / "work" / "carnot"))
EXT = Path(os.environ.get("EXT", Path.home() / "personal" / "picox" / "ext"))   # as the top Makefile's EXT


def fetch() -> Path:
    """The suite at SUITE_REV in dl/, and a working copy of it in build/conformance (its results kept)."""
    src = TOP / "dl" / "mmbasic-conformance"
    if not (src / ".git").exists():
        subprocess.run(["git", "clone", "-q", SUITE_URL, str(src)], check=True)
    have = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if have != SUITE_REV:
        subprocess.run(["git", "-C", str(src), "fetch", "-q", "origin"], check=True)
        subprocess.run(["git", "-C", str(src), "checkout", "-q", SUITE_REV], check=True)
    dst = TOP / "build" / "conformance"
    results = dst / "results"
    keep = None
    if results.exists():
        keep = TOP / "build" / ".conformance-results"
        shutil.rmtree(keep, ignore_errors=True)
        results.rename(keep)
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git"))
    if keep:
        keep.rename(results)
    return dst


def build_apps():
    """The loadable programs the native tier puts on the board (zipapp.bas, sql.bas), built in src/picomite by their
    own make.py with the toolchain the firmware is built with: a fresh src/picomite has none."""
    tree = TOP / "src" / "picomite"
    env = dict(os.environ, PATH=str(EXT / "usr" / "bin") + os.pathsep + os.environ.get("PATH", ""))
    for app, product in (("zip", "out/zip.app"), ("sql", "out/mod/sql.mod")):
        if not (tree / "apps" / app / product).exists():
            print("building apps/%s (for the native tier)" % app)
            subprocess.run([sys.executable, str(tree / "apps" / app / "make.py")], cwd=tree, env=env, check=True,
                           stdout=subprocess.DEVNULL)


def configure(suite: Path, alloc: str):
    picomite = (TOP / "src" / "picomite").as_posix()
    for name in ("suite.toml", "borrowed.toml"):
        p = suite / name
        t = p.read_text()
        t = t.replace('picomite = "D:/Dropbox/PicoMite/PicoMite"', 'picomite = "%s"' % picomite)
        if name == "borrowed.toml":                # the CMM2 tree's programs are not here: their entries go
            head, *blocks = t.split("[[borrowed]]")
            t = head + "".join("[[borrowed]]" + b for b in blocks if 'path = "cmm2:' not in b)
        p.write_text(t)
    st = (HERE / "affj.toml").read_text()
    st += '\nreset = ["%s", "%s", "--alloc-id", "%s", "cycle", "--delay", "3"]\n' % (
        sys.executable, (CARNOT / "target_manager/src/power_client.py").as_posix(), alloc)
    (suite / "stations" / "affj.toml").write_text(st)
    ours = HERE / "xfail.toml"
    if ours.exists():
        with open(suite / "xfail.toml", "a") as f:
            f.write("\n# ---- tests/conformance/xfail.toml (picomite_affj)\n" + ours.read_text())


def main() -> int:
    args = sys.argv[1:]
    if "--alloc-id" not in args:
        print(__doc__)
        return 2
    i = args.index("--alloc-id")
    alloc = args[i + 1]
    del args[i:i + 2]
    suite = fetch()
    build_apps()
    configure(suite, alloc)
    sys.path.insert(0, str(HERE))
    import carnot_serial
    carnot_serial.install()
    sys.path.insert(0, str(suite))
    os.chdir(suite)
    sys.argv = [str(suite / "mmct.py"), "run", "affj", "--port", "carnot:" + alloc] + args
    import mmct
    return mmct.main()


if __name__ == "__main__":
    sys.exit(main())
