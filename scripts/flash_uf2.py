#!/usr/bin/env python3
"""Flash a UF2 image to an RP2040 / RP2350 board on a carnot target manager.

The board is put in its boot ROM's USB mass-storage mode (BOOTSEL) by holding
its BOOTSEL-function button (on the AFFJ: btn1) across a reset, the UF2 is
written to the boot ROM's disk on the target manager, and the boot ROM reboots
into the new image by itself. Optionally the script then waits for a console
pattern that proves the new firmware is running.

    flash_uf2.py --alloc-id <id> build/PicoMite.uf2
    flash_uf2.py --alloc-id <id> build/PicoMite.uf2 --expect "Keyboard Connected"

Steps (each through carnot, from the allocation's grant):
  1. Check the UF2 (magic, block numbering, family ids) before touching the board.
  2. Power on (power service); hold the BOOTSEL button (button service) and press
     reset (or, with --reset-button none, power-cycle) so the boot ROM starts
     with the button down. If the boot ROM doesn't show up, try again (the last
     try a power-cycle): it occasionally fails to appear on the TM's USB.
  3. Wait for the boot ROM's USB device (2e8a:0003 RP2040 / 2e8a:000f RP2350) on
     the target manager, release the button, and refuse a UF2 whose family the
     chip won't accept.
  4. scp the UF2 to the target manager and write it to the boot ROM's block
     device (raw: the boot ROM takes UF2 blocks in any sector, no mount needed).
  5. Wait for the boot ROM to leave USB (it reboots into the image); if it
     stays, press reset once.
  6. With --expect, wait for the pattern on the console (serial service).
If the board is already in BOOTSEL (boot ROM on USB), step 2 is skipped.

The USB side is not a carnot service yet, so steps 3-5 run over ssh as the
target manager's login user (carnot system standard: carnot / carnot123, also
the sudo password; override with $CARNOT_SSH_USER / $CARNOT_SUDO_PASSWORD).

Requires $CARNOT_HOME (the carnot checkout; default ~/work/carnot) for the
client CLIs. Keeps the allocation alive for its own run.

Exit codes:
  0  flashed (and --expect matched, if given)
  2  setup error: bad arguments, unreadable / invalid UF2, UF2 family the chip
     won't accept, no allocation / grant, missing service or button, ssh failure
  3  timed out: the boot ROM never appeared, or --expect did not match
  4  the device failed: the write failed, or the boot ROM stayed on USB after
     the write and a reset
"""

import argparse
import json
import os
import shlex
import struct
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

EXIT_OK, EXIT_SETUP, EXIT_TIMEOUT, EXIT_DEVICE = 0, 2, 3, 4

UF2_MAGIC0, UF2_MAGIC1, UF2_MAGIC_END = 0x0A324655, 0x9E5D5157, 0x0AB16F30
UF2_FLAG_NOT_MAIN_FLASH, UF2_FLAG_FAMILY_ID = 0x00000001, 0x00002000

FAMILIES = {
    0xE48BFF56: "rp2040",
    0xE48BFF57: "absolute",
    0xE48BFF58: "data",
    0xE48BFF59: "rp2350-arm-s",
    0xE48BFF5A: "rp2350-riscv",
    0xE48BFF5B: "rp2350-arm-ns",
}
# Boot ROM USB product id -> chip, and the families its UF2 loader accepts.
# (RP2350 SDK images may lead with an 'absolute' block: the RP2350-E10 workaround.)
BOOTROM_PIDS = {"0003": "rp2040", "000f": "rp2350"}
CHIP_ACCEPTS = {
    "rp2040": {"rp2040"},
    "rp2350": {"rp2350-arm-s", "rp2350-riscv", "rp2350-arm-ns", "absolute", "data"},
}


class Fail(Exception):
    def __init__(self, code: int, msg: str):
        super().__init__(msg)
        self.code = code


def log(msg: str) -> None:
    print(f"[flash_uf2 {time.strftime('%H:%M:%S')}] {msg}", flush=True)


# --- UF2 -------------------------------------------------------------------

def check_uf2(path: Path) -> dict:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise Fail(EXIT_SETUP, f"cannot read {path}: {exc}")
    if not data or len(data) % 512:
        raise Fail(EXIT_SETUP, f"{path}: {len(data)} bytes, not a whole number of 512-byte UF2 blocks")
    families, lo, hi, nblocks = set(), None, None, 0
    for off in range(0, len(data), 512):
        m0, m1, flags, addr, size, blockno, numblocks, fam = struct.unpack_from("<8I", data, off)
        (mend,) = struct.unpack_from("<I", data, off + 508)
        if (m0, m1, mend) != (UF2_MAGIC0, UF2_MAGIC1, UF2_MAGIC_END):
            raise Fail(EXIT_SETUP, f"{path}: block at offset {off} has no UF2 magic")
        if blockno >= numblocks:
            raise Fail(EXIT_SETUP, f"{path}: block {blockno} of {numblocks} at offset {off}")
        if not flags & UF2_FLAG_FAMILY_ID:
            raise Fail(EXIT_SETUP, f"{path}: block at offset {off} has no family id")
        families.add(FAMILIES.get(fam, f"unknown-{fam:#010x}"))
        if not flags & UF2_FLAG_NOT_MAIN_FLASH and FAMILIES.get(fam) != "absolute":
            lo = addr if lo is None else min(lo, addr)
            hi = addr + size if hi is None else max(hi, addr + size)
        nblocks += 1
    unknown = sorted(f for f in families if f.startswith("unknown"))
    if unknown:
        raise Fail(EXIT_SETUP, f"{path}: not an RP2040/RP2350 image (families {sorted(families)})")
    return {"blocks": nblocks, "families": families, "lo": lo, "hi": hi}


# --- carnot clients ----------------------------------------------------------

class Carnot:
    def __init__(self, home: Path, alloc_id: str):
        self.home, self.alloc_id = home, alloc_id
        self.env = dict(os.environ, CARNOT_ALLOC_ID=alloc_id)

    def cli(self, rel: str, *args: str, check: bool = True, timeout: float = 120) -> subprocess.CompletedProcess:
        cmd = [sys.executable, str(self.home / rel), *args]
        try:
            r = subprocess.run(cmd, env=self.env, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise Fail(EXIT_TIMEOUT, f"{rel} {' '.join(args)}: no answer in {timeout:.0f} s")
        if check and r.returncode:
            raise Fail(EXIT_SETUP, f"{rel} {' '.join(args)} failed ({r.returncode}): "
                                   f"{(r.stderr or r.stdout).strip()}")
        return r

    def grant(self) -> dict:
        return json.loads(self.cli("lab_manager/src/lab_client.py", "grant", self.alloc_id).stdout)

    def keepalive(self) -> None:
        subprocess.Popen([sys.executable, str(self.home / "lab_manager/src/lab_client.py"), "keepalive",
                          self.alloc_id, "--while-pid", str(os.getpid()), "--max", "1h"],
                         env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)

    def power(self, op: str) -> None:
        self.cli("target_manager/src/power_client.py", op)

    def button(self, *args: str) -> dict:
        r = self.cli("target_manager/src/button_client.py", *args)
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def serial(self, host: str, *args: str, check: bool = True, timeout: float = 120) -> subprocess.CompletedProcess:
        return self.cli("target_manager/src/serial_client.py", "--host", host, *args,
                        check=check, timeout=timeout)


# --- target manager (ssh) -------------------------------------------------------

class TM:
    def __init__(self, addr: str):
        self.addr = addr
        self.user = os.environ.get("CARNOT_SSH_USER", "carnot")
        self.sudo_pw = os.environ.get("CARNOT_SUDO_PASSWORD", "carnot123")
        self.dest = f"{self.user}@{addr}"
        self.opts = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]

    def ssh(self, cmd: str, stdin: str | None = None, timeout: float = 60) -> subprocess.CompletedProcess:
        try:
            r = subprocess.run(["ssh", *self.opts, self.dest, cmd], input=stdin,
                               capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise Fail(EXIT_SETUP, f"ssh {self.dest}: no answer in {timeout:.0f} s")
        if r.returncode == 255:
            raise Fail(EXIT_SETUP, f"ssh {self.dest} failed: {r.stderr.strip()}")
        return r

    def bootrom(self) -> list[dict]:
        """Boot ROM USB devices on the TM: [{chip, serial, disk}] (disk may be None
        for a moment after enumeration, until the block device appears)."""
        script = r'''for d in /sys/bus/usb/devices/*; do
  [ "$(cat $d/idVendor 2>/dev/null)" = 2e8a ] || continue
  p=$(cat $d/idProduct); s=$(cat $d/serial 2>/dev/null)
  disk=$(ls /dev/disk/by-id/usb-RPI_RP2*_${s}-0:0 2>/dev/null | head -1)
  echo "$p $s ${disk:--}"
done'''
        out = []
        for line in self.ssh(script).stdout.split("\n"):
            parts = line.split()
            if len(parts) == 3 and parts[0] in BOOTROM_PIDS:
                out.append({"chip": BOOTROM_PIDS[parts[0]], "serial": parts[1],
                            "disk": None if parts[2] == "-" else parts[2]})
        return out

    def scp(self, src: Path, dst: str) -> None:
        r = subprocess.run(["scp", "-q", *self.opts, str(src), f"{self.dest}:{dst}"],
                           capture_output=True, text=True, timeout=120)
        if r.returncode:
            raise Fail(EXIT_SETUP, f"scp to {self.dest}:{dst} failed: {r.stderr.strip()}")


def wait_bootrom(tm: TM, timeout: float, want_disk: bool = True) -> dict | None:
    end = time.monotonic() + timeout
    while True:
        devs = tm.bootrom()
        if len(devs) > 1:
            raise Fail(EXIT_SETUP, f"more than one RP boot ROM on {tm.addr}: {devs}")
        if devs and (devs[0]["disk"] or not want_disk):
            return devs[0]
        if time.monotonic() >= end:
            return None
        time.sleep(0.5)


def wait_bootrom_gone(tm: TM, timeout: float) -> bool:
    end = time.monotonic() + timeout
    while tm.bootrom():
        if time.monotonic() >= end:
            return False
        time.sleep(0.5)
    return True


# --- main -----------------------------------------------------------------------

def reset_board(cn: Carnot, reset_button: str | None) -> None:
    if reset_button:
        cn.button("press", reset_button, "--for", "0.2", "--wait")
    else:
        cn.power("cycle")


def flash(args) -> int:
    uf2 = Path(args.uf2)
    info = check_uf2(uf2)
    log(f"{uf2}: {info['blocks']} blocks, families {sorted(info['families'])}, "
        f"flash {info['lo']:#010x}-{info['hi']:#010x}" if info["lo"] is not None else
        f"{uf2}: {info['blocks']} blocks, families {sorted(info['families'])}")

    if not args.alloc_id:
        raise Fail(EXIT_SETUP, "no allocation: pass --alloc-id or set $CARNOT_ALLOC_ID")
    home = Path(args.carnot_home).expanduser()
    if not (home / "lab_manager/src/lab_client.py").is_file():
        raise Fail(EXIT_SETUP, f"carnot checkout not found at {home} (set $CARNOT_HOME)")
    cn = Carnot(home, args.alloc_id)
    grant = cn.grant()
    target, svcs = grant.get("target"), grant.get("services", {})
    for need in ("button", "power", "serial") if args.expect else ("button", "power"):
        if need not in svcs:
            raise Fail(EXIT_SETUP, f"target {target} has no {need} service in its grant")
    cn.keepalive()
    tm = TM(grant["tm_addr"])
    serial_host = urllib.parse.urlsplit(svcs.get("serial", "")).hostname
    reset_button = None if args.reset_button == "none" else args.reset_button
    buttons = cn.button("state").get("buttons", {})
    for b in (args.bootsel_button, reset_button):
        if b and b not in buttons:
            raise Fail(EXIT_SETUP, f"target {target} has no button {b!r} (has {sorted(buttons)})")
    log(f"target {target} ({grant.get('product')}) on {grant.get('tm_host')} {tm.addr}")

    dev = wait_bootrom(tm, 0, want_disk=True)
    if dev:
        log(f"boot ROM already on USB ({dev['chip']} {dev['serial']})")
    else:
        cn.power("on")
        # Up to three tries: the boot ROM occasionally fails to show up on the
        # target manager's USB (seen on tm6, 2026-12-28). The last try is a
        # power-cycle (cold start) with the button held.
        tries = [reset_button, reset_button, None] if reset_button else [None, None]
        for n, how in enumerate(tries, 1):
            log(f"entering BOOTSEL (try {n}/{len(tries)}): hold {args.bootsel_button}, "
                + (f"press {how}" if how else "power-cycle"))
            hold = args.bootsel_hold_s + (0 if how else 15)
            cn.button("press", args.bootsel_button, "--for", f"{hold}")
            try:
                reset_board(cn, how)
                dev = wait_bootrom(tm, args.bootrom_timeout)
            finally:
                cn.button("release", args.bootsel_button)
            if dev:
                break
            log(f"boot ROM did not appear within {args.bootrom_timeout:.0f} s")
        if not dev:
            raise Fail(EXIT_TIMEOUT, f"boot ROM did not appear on {tm.addr} after {len(tries)} tries "
                                     f"(is the board's USB wired to the TM?)")
        log(f"boot ROM up: {dev['chip']} serial {dev['serial']} disk {dev['disk']}")

    accepts = CHIP_ACCEPTS[dev["chip"]]
    if not info["families"] & accepts or info["families"] - accepts:
        reset_board(cn, reset_button)   # leave it running its old image, not in BOOTSEL
        raise Fail(EXIT_SETUP, f"{uf2} is for {sorted(info['families'])}; the {dev['chip']} "
                               f"boot ROM takes {sorted(accepts)}")

    session = None
    if args.expect:
        session = cn.serial(serial_host, "attach").stdout.strip()

    remote = f"/tmp/flash_uf2-{os.getpid()}.uf2"
    tm.scp(uf2, remote)
    log(f"writing {uf2.name} to {dev['disk']}")
    cmd = (f"sudo -S -p '' dd if={remote} of={shlex.quote(dev['disk'])} bs=64k "
           f"oflag=direct conv=fsync status=none; rc=$?; rm -f {remote}; exit $rc")
    r = tm.ssh(cmd, stdin=tm.sudo_pw + "\n", timeout=120)
    if r.returncode:
        raise Fail(EXIT_DEVICE, f"write to {dev['disk']} failed ({r.returncode}): {r.stderr.strip()}")

    if not wait_bootrom_gone(tm, args.reboot_timeout):
        log(f"boot ROM still on USB {args.reboot_timeout:.0f} s after the write; resetting")
        reset_board(cn, reset_button)
        if not wait_bootrom_gone(tm, args.reboot_timeout):
            raise Fail(EXIT_DEVICE, "boot ROM still on USB after the write and a reset: "
                                    "the image was not accepted")
    log("boot ROM left USB: running the new image")

    if args.expect:
        r = cn.serial(serial_host, "--session", session, "expect", *args.expect,
                      "--timeout", str(args.expect_timeout), check=False,
                      timeout=args.expect_timeout + 60)
        try:
            res = json.loads(r.stdout)
        except ValueError:
            raise Fail(EXIT_SETUP, f"serial expect failed: {(r.stderr or r.stdout).strip()}")
        if res.get("outcome") != "match":
            raise Fail(EXIT_TIMEOUT, f"console: no {args.expect} within {args.expect_timeout:.0f} s "
                                     f"({res.get('outcome')})")
        log(f"console matched {res.get('pattern', args.expect)!r}")
    log("done")
    return EXIT_OK


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                epilog="exit codes: 0 ok, 2 setup error, 3 timed out, 4 device failed")
    p.add_argument("uf2", help="UF2 image to flash")
    p.add_argument("--alloc-id", default=os.environ.get("CARNOT_ALLOC_ID"),
                   help="lab allocation of the target (else $CARNOT_ALLOC_ID)")
    p.add_argument("--carnot-home", default=os.environ.get("CARNOT_HOME", "~/work/carnot"),
                   help="carnot checkout, for the client CLIs (else $CARNOT_HOME, else ~/work/carnot)")
    p.add_argument("--bootsel-button", default="btn1",
                   help="button service name of the button wired as BOOTSEL (default btn1)")
    p.add_argument("--reset-button", default="reset",
                   help="button service name of the reset button, or 'none' to power-cycle "
                        "instead (default reset)")
    p.add_argument("--bootsel-hold-s", type=float, default=5,
                   help="how long the BOOTSEL button is held at most (default 5)")
    p.add_argument("--bootrom-timeout", type=float, default=10,
                   help="seconds to wait for the boot ROM on USB (default 10)")
    p.add_argument("--reboot-timeout", type=float, default=10,
                   help="seconds to wait for the boot ROM to reboot into the image (default 10)")
    p.add_argument("--expect", nargs="+", metavar="REGEX",
                   help="console pattern(s) that prove the new image runs")
    p.add_argument("--expect-timeout", type=float, default=10,
                   help="seconds to wait for --expect (default 10)")
    args = p.parse_args()
    try:
        return flash(args)
    except Fail as exc:
        log(f"error: {exc}")
        return exc.code
    except KeyboardInterrupt:
        return EXIT_SETUP


if __name__ == "__main__":
    raise SystemExit(main())
