#!/usr/bin/env python3
"""Smoke test for PicoMite on the Adafruit Fruit Jam, on the carnot lab rig (target `affj`, tm6).

Checks that a running PicoMite FRUITJAM build has each of the spec's features working, through carnot's services:

  console   the serial console (uart1, GP8/GP9) runs commands
  options   the FRUITJAM factory defaults (HDMI pins, system I2C, I2S audio, SDIO card)
  display   DVI out (HSTX): solid red, green and blue boxes come out as those colours (capture stick)
  keyboard  a USB keyboard on the AFFJ's USB-A hub (tm6's USB gadget) types a command
  mouse     a USB boot mouse on the hub moves and clicks (DEVICE(MOUSE ...))
  restart   CPU RESTART brings the USB devices back (3 times)
  flashwrite USB keeps working through writes to the flash (the A: drive), where core 0 has interrupts off
  codec     the TLV320DAC3100 answers on the system I2C, set up (DAC setup register = &HD4); it sees the rig's plug in
            the headphone jack, and the speaker is off while it is in
  audio     PLAY TONE 1000 comes out of the line out at 1 kHz, clean (audio input service), and PLAY TONE's
            left and right come out on the left and right channels, every time (capture ch0 = tip = L, ch1 = R); a
            silent left stays quiet while the right plays (the speaker driver, when on, put noise on it)
  sdcard    B: is readable (skipped, not failed, if no card is in the slot)

Flash first (scripts/flash_uf2.py), or pass --uf2 to flash here. Needs an allocation (`lab_client.py request affj`)
and $CARNOT_HOME (default ~/work/carnot). It switches the USB gadget's profile and puts it back.

    tests/smoke.py --alloc-id <id> [--uf2 build/PicoMite.uf2] [--only keyboard,audio]

Exit: 0 all passed, 1 a check failed, 2 setup error.
"""
import argparse
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CARNOT = Path(os.environ.get("CARNOT_HOME", Path.home() / "work" / "carnot"))

# A boot-protocol mouse (3 buttons, X, Y, wheel: 4-byte reports). carnot's own `mouse` function is a report-protocol
# mouse, which PicoMite (like most hosts' boot drivers) doesn't take as a mouse.
BOOT_MOUSE_DESC = "05010902A1010901A1000509190129031500250195037501810295017505810305010930093109381581257F750895038106C0C0"


class Rig:
    def __init__(self, alloc: str):
        self.alloc = alloc
        grant = json.loads(self._run(CARNOT / "lab_manager/src/lab_client.py", "grant", alloc, alloc_arg=False))
        self.tm = grant["tm_addr"]
        self.sid = None

    def _run(self, script, *args, alloc_arg=True, timeout=120, check=True) -> str:
        cmd = [sys.executable, str(script)]
        if alloc_arg:
            cmd += ["--alloc-id", self.alloc]
        cmd += [str(a) for a in args]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if check and r.returncode not in (0, 2):
            raise RuntimeError(f"{' '.join(cmd[1:3])}: exit {r.returncode}: {r.stderr.strip()[-300:]}")
        return r.stdout

    # console --------------------------------------------------------------------------------------------------
    def serial(self, *args, timeout=60) -> str:
        cmd = [sys.executable, str(CARNOT / "target_manager/src/serial_client.py"), "--host", self.tm]
        if self.sid:
            cmd += ["--session", self.sid]
        r = subprocess.run(cmd + list(args), capture_output=True, text=True, timeout=timeout)
        return r.stdout

    def attach(self):
        self.sid = None
        self.sid = self.serial("attach").strip().splitlines()[-1]

    def expect(self, pattern: str, timeout: float = 10, send: str | None = None) -> str | None:
        """Wait for pattern (regex) on the console, after sending a line if given; the match, or None."""
        args = ["expect", "--timeout", str(timeout)]
        if send is not None:
            args += ["--send", send]
        out = self.serial(*args, pattern, timeout=timeout + 30)
        try:
            j = json.loads(out)
        except json.JSONDecodeError:
            return None
        return j.get("match") if j.get("outcome") == "match" else None

    def command(self, line: str, pattern: str, timeout: float = 10) -> str | None:
        self.attach()
        return self.expect(pattern, timeout, send=line)

    # other services -------------------------------------------------------------------------------------------
    def usb(self, *args):
        return self._run(CARNOT / "target_manager/src/usb_client_cli.py", *args)

    def display(self, *args):
        return json.loads(self._run(CARNOT / "target_manager/src/display_client.py", *args))

    def audio(self, *args):
        return self._run(CARNOT / "target_manager/src/audio_in_client.py", *args)


class Checks:
    def __init__(self):
        self.failed = 0

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""), flush=True)
        if not ok:
            self.failed += 1
        return ok

    def skip(self, name: str, why: str):
        print(f"SKIP  {name}  ({why})", flush=True)


def t_console(rig, c):
    n = random.randint(1000, 9999)
    c.check("console: print over the serial console", rig.command(f'print "sum=";{n}+1', f"sum= {n + 1}") is not None)


def t_options(rig, c):
    rig.attach()
    rig.expect(r"AUDIO I2S[^\n]*\n", 10, send="option list")
    log = rig.serial("read-log").replace("\r", "")
    listing = log[log.rfind("option list"):]
    for want in ("OPTION SERIAL CONSOLE COM2,GP8,GP9", "OPTION HDMI PINS  1, 3, 5, 7", "OPTION SYSTEM I2C GP20,GP21",
                 "OPTION AUDIO I2S GP26,GP24", "OPTION SDCARD SDIO GP34, GP35, GP36"):
        c.check(f"options: {want}", want in listing)


def t_display(rig, c):
    # MODE 3 (640x480, 16 colours): MODE 1, the default, is monochrome
    rig.command("mode 3:cls:box 40,40,160,120,1,rgb(red),rgb(red):box 240,40,160,120,1,rgb(green),rgb(green)"
                ":box 440,40,160,120,1,rgb(blue),rgb(blue)", r"\n> ", 10)
    time.sleep(1.0)
    for name, x, want in (("red", 80, 0), ("green", 280, 1), ("blue", 480, 2)):
        r = rig.display("region", f"{x},70,80,60")["results"]["region"]
        mean = r["mean"]
        ok = mean[want] > 200 and all(mean[i] < 60 for i in range(3) if i != want)
        c.check(f"display: {name} box", ok, f"mean RGB {mean}")
    rig.command("mode 1:cls", r"\n> ", 5)


def t_keyboard(rig, c):
    rig.attach()
    n = random.randint(1000, 9999)
    rig.usb("type", f'print "kb=";{n}+1')
    rig.usb("key", "enter")
    c.check("keyboard: a line typed on the USB keyboard runs", rig.expect(f"kb= {n + 1}", 10) is not None)


def t_mouse(rig, c):
    prof = json.loads(rig.usb("profile")).get("name", "controller")
    if prof.startswith("("):  # an inline profile can't be switched back to by name
        prof = "controller"
    try:
        rig.attach()
        rig.usb("profile", "--wait", "5", "--json", json.dumps({"functions": [
            {"kind": "keyboard", "name": "keyboard"},
            {"kind": "hid", "name": "bootmouse", "report_desc": BOOT_MOUSE_DESC, "report_length": 4, "subclass": 1,
             "protocol": 2, "out": False}]}))
        m = rig.expect(r"Mouse Connected on channel (\d)", 15)
        if not c.check("mouse: a boot mouse on the hub mounts", m is not None):
            return
        ch = m.strip()[-1]
        time.sleep(1.5)  # (PicoMite starts polling a new HID device about a second after it mounts)
        before = rig.command(f"? DEVICE(MOUSE {ch},X)", r"\n ?-?\d+\s*\n")
        for _ in range(5):
            rig.usb("hid", "report", "bootmouse", "00140a00")  # +20, +10
            time.sleep(0.05)
        rig.usb("hid", "report", "bootmouse", "01000000")  # left button down
        time.sleep(0.3)
        got = rig.command(f'? "m=";DEVICE(MOUSE {ch},X);DEVICE(MOUSE {ch},Y);DEVICE(MOUSE {ch},L)',
                          r"\nm= ?-?\d[^\n]*\n")  # (numbers print with a leading space)
        rig.usb("hid", "report", "bootmouse", "00000000")
        vals = [int(v) for v in got.split("=", 1)[1].split()] if got else []
        x0 = int(before.strip()) if before and before.strip().lstrip("-").isdigit() else None
        c.check("mouse: moves and clicks", len(vals) == 3 and x0 is not None and vals[0] > x0 and vals[2] == 1,
                f"before X={x0}, after X,Y,L={vals}")
    finally:
        rig.usb("profile", "--wait", "5", prof)
        time.sleep(2)


def t_restart(rig, c):
    ok = 0
    for _ in range(3):
        rig.attach()
        rig.serial("send", "cpu restart")
        ok += rig.expect("Keyboard Connected", 20) is not None
    c.check("restart: USB comes back after CPU RESTART", ok == 3, f"{ok}/3")
    time.sleep(2)


def t_flashwrite(rig, c):
    m = rig.command('for z=1 to 20:open "a:/smoke"+str$(z)+".txt" for output as #1:print #1,string$(200,"y"):close #1'
                    ':kill "a:/smoke"+str$(z)+".txt":next:print "flashok"', r"\nflashok", 120)
    c.check("flashwrite: 20 files written to A:", m is not None)
    time.sleep(1)
    rig.attach()
    n = random.randint(1000, 9999)
    rig.usb("type", f'print "fw=";{n}+1')
    rig.usb("key", "enter")
    c.check("flashwrite: the USB keyboard still works after them", rig.expect(f"fw= {n + 1}", 10) is not None)


def t_codec(rig, c):
    m = rig.command('i2c write &h18,0,2,0,0:i2c write &h18,1,1,63:i2c read &h18,0,1,cdac%:? "dac=";hex$(cdac%);mm.i2c',
                    r"\ndac=[0-9A-F]+[^\n]*\n")
    c.check("codec: TLV320DAC3100 set up (reg 63 = &HD4)", m is not None and "D4" in m and m.strip().endswith("0"),
            (m or "").strip())
    # Headphone detection: the rig's capture cable is in the jack, so the codec reports headphones (P0 R67 bits 6-5 =
    # 01 or 11, R46 bit 4) and tlv320_poll has the class-D speaker powered down (P1 R32 bit 7)
    time.sleep(0.5)
    m = rig.command('i2c write &h18,0,2,0,0:i2c write &h18,1,1,67:i2c read &h18,0,1,chd%:i2c write &h18,1,1,46'
                    ':i2c read &h18,0,1,chs%:? "hp=";hex$(chd%,2);" ";hex$(chs%,2)', r"\nhp=[^\n]*\n")
    v = [int(x, 16) for x in m.split("=")[1].split()] if m else [0, 0]
    c.check("codec: headphone detection sees the plug in the jack", (v[0] >> 5) & 1 and v[1] & 0x10,
            (m or "").strip())
    m = rig.command('i2c write &h18,0,2,0,1:i2c write &h18,1,1,32:i2c read &h18,0,1,cspk%:i2c write &h18,0,2,0,0'
                    ':? "spk=";hex$(cspk%,2)', r"\nspk=[^\n]*\n")
    c.check("codec: the speaker is off while headphones are in", m is not None and not int(m.split("=")[1], 16) & 0x80,
            (m or "").strip())


def t_audio(rig, c):
    rig.attach()
    t0 = rig.audio("mark").strip()
    rig.serial("send", "play tone 1000,1000,2000")
    time.sleep(2.5)
    r = json.loads(rig.audio("capture", "--from-wall", t0, "--duration", "2", "--analyze", "levels,pitch,thd"))
    res = r.get("results", {})
    f0 = res.get("pitch", {}).get("f0_hz", 0)
    rms = res.get("levels", {}).get("rms_dbfs", -200)
    thd = res.get("thd", {}).get("thd_pct", 100)
    c.check("audio: PLAY TONE 1000 is 1 kHz at the line out", abs(f0 - 1000) < 2, f"f0 {f0:.2f} Hz")
    c.check("audio: level", -20 < rms < -1, f"{rms} dBFS rms")
    c.check("audio: distortion", thd < 1.0, f"THD {thd:.2f} %")
    # Left and right: a different tone on each side, several times over, since a word-per-channel I2S FIFO that ran
    # dry swapped them at random on each PLAY (io/PicoMiteI2S.pio)
    got = []
    for _ in range(4):
        t0 = rig.audio("mark").strip()
        rig.serial("send", "play tone 1000,1500,1200")
        time.sleep(1.5)
        clip = json.loads(rig.audio("capture", "--from-wall", str(float(t0) + 0.3), "--duration", "0.8"))["clip"]
        f = []
        for ch in ("0", "1"):
            r = json.loads(rig.audio("analyze", clip, "--analyze", "pitch", "--channel", ch)).get("results", {})
            f.append(r.get("pitch", {}).get("f0_hz") or 0)
        got.append(f)
    c.check("audio: PLAY TONE 1000,1500 has 1 kHz on the left, 1.5 kHz on the right (x4)",
            all(abs(l - 1000) < 2 and abs(r - 1500) < 2 for l, r in got),
            " ".join(f"L{l:.0f}/R{r:.0f}" for l, r in got))
    t0 = rig.audio("mark").strip()
    rig.serial("send", "play tone 0,1500,1200")
    time.sleep(1.5)
    clip = json.loads(rig.audio("capture", "--from-wall", str(float(t0) + 0.3), "--duration", "0.8"))["clip"]
    rms = json.loads(rig.audio("analyze", clip, "--analyze", "levels", "--channel", "0")).get("results", {}) \
        .get("levels", {}).get("rms_dbfs", 0)
    c.check("audio: a silent left is quiet while the right plays", rms < -60, f"left {rms} dBFS rms")


def t_sdcard(rig, c):
    m = rig.command('drive "b:":files', r"SD Card not found|no valid FAT|\d+ files?|\d+ director|rror[^\n]*", 15)
    if m and "not found" in m:
        c.skip("sdcard: B: readable", "no card in the slot")
        return
    if not c.check("sdcard: B: readable", m is not None and "rror" not in m and "FAT" not in m, (m or "").strip()):
        return
    n = random.randint(1000, 9999)
    got = rig.command(f'open "b:/smoke.txt" for output as #1:print #1,"sd{n}":close #1'
                      f':open "b:/smoke.txt" for input as #1:line input #1,a$:close #1:kill "b:/smoke.txt"'
                      f':? "got=";a$:drive "a:"', r"\ngot=[^\n]*\n|rror[^\n]*", 15)
    c.check("sdcard: write, read back and delete a file", got is not None and f"sd{n}" in got, (got or "").strip())


TESTS = {"console": t_console, "options": t_options, "display": t_display, "keyboard": t_keyboard,
         "mouse": t_mouse, "restart": t_restart, "flashwrite": t_flashwrite, "codec": t_codec, "audio": t_audio, "sdcard": t_sdcard}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--alloc-id", default=os.environ.get("CARNOT_ALLOC_ID"), required=False)
    p.add_argument("--uf2", help="flash this image first (scripts/flash_uf2.py)")
    p.add_argument("--only", help="comma-separated checks: " + ",".join(TESTS))
    a = p.parse_args()
    if not a.alloc_id:
        print("error: --alloc-id (or $CARNOT_ALLOC_ID) is required", file=sys.stderr)
        return 2
    try:
        rig = Rig(a.alloc_id)
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if a.uf2:
        r = subprocess.run([sys.executable, str(HERE.parent / "scripts/flash_uf2.py"), "--alloc-id", a.alloc_id,
                            a.uf2, "--expect", "Keyboard Connected", "--expect-timeout", "60"])
        if r.returncode:
            print(f"error: flashing failed (exit {r.returncode})", file=sys.stderr)
            return 2
        time.sleep(2)
    names = a.only.split(",") if a.only else list(TESTS)
    c = Checks()
    for n in names:
        if n not in TESTS:
            print(f"error: no check {n!r}", file=sys.stderr)
            return 2
        try:
            TESTS[n](rig, c)
        except Exception as e:
            c.check(f"{n}: ran", False, str(e)[:200])
    print(f"{'all passed' if not c.failed else f'{c.failed} failed'}")
    return 1 if c.failed else 0


if __name__ == "__main__":
    sys.exit(main())
