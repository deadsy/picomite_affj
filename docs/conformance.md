# MMBasic conformance suite on the Fruit Jam

Run on 30 December 2026 against this port (`COMPILE=FRUITJAM`) on the carnot lab's Fruit Jam (target `affj`, tm6).

| | |
|---|---|
| Suite | [UKTailwind/mmbasic-conformance](https://github.com/UKTailwind/mmbasic-conformance) `d585d00` (30 Dec 2026, "Checks for ten faults of 30 December 2026") |
| Firmware | PicoMite `7fb51c9` (30 Dec 2026) + `src/patches/001-007`; `MM.DEVICE$` "PicoMiteHDMIUSB RP2350B", `MM.VER` 8.000059 |
| Options | the factory defaults (`docs/FruitJam.md` in patch 005): HDMI 640x480 at 252 MHz, SDIO SD card, I2S audio, PSRAM |
| Keyword surface | checked against the suite's `surface/8.00.00RC9/HDMIUSB.json`: the same 218 commands and 159 functions |
| Harness | `tests/conformance/run.py` (below) |

## Result

| | modules run | pass | fail | known failure | n/a | checks ok | checks failed | known | skipped |
|---|---|---|---|---|---|---|---|---|---|
| **Final** (PicoMite 7fb51c9) | 96 | 91 | 4 | 1 | 15 | 2407 | 0 | 9 | 4 |
| Before (PicoMite abe71fe, 27 Dec) | 96 | 78 | 18 | 0 | 15 | 2172 | 76 | 0 | 4 |

The final run is red: four modules (flow, threadwait, timing, pio) stop at an MMBasic error. The suite counts a stopped
module as red even when its failed check is a listed known failure, because the checks after the error never ran. Only
one failure, pio, comes from the port, and that is a resource trade-off kept on purpose. The other three, and
longself, are interpreter faults that upstream has not fixed yet: the suite's checks for them were committed on
30 December, after PicoMite's latest commit.

By tier (final): core 29 pass, 3 fail, 1 known failure, 2 n/a; cap 13 pass, 1 fail, 6 n/a; native 7 pass, 1 n/a;
net 4 n/a; borrowed (the self-checking programs in PicoMite's `Testfiles/`) 41 pass, 2 n/a; the keyword surface passes.

## What was fixed

1. **Upstream PicoMite moved from `abe71fe` to `7fb51c9`** (`PICOMITE_VER` in `src/Makefile`). All 7 patches apply
   unchanged, and the image keeps 11.4 KB of flash margin. `tests/smoke.py` passes on the board: console, options,
   display, keyboard, mouse, restart, flash writes, codec, audio and SD. This removed 67 of the 76 failures,
   all of them interpreter faults that upstream fixed between 27 and 30 December:
   - **`heldstr`** (30 failures, then a crash: `*** FAULT`) and **`once`** (5 failures, then a hang). A string
     changed by a FUNCTION in the same statement, and arguments worked out more than once. Fixed by 55c1652 and 4f2fb43.
   - **`oncedraw`** (12): the drawing commands worked out array-element arguments more than once (4f2fb43).
   - **`arrays`** (4): ARRAY ADD/SET with an element of the array it writes to, and ARRAY SET of a text longer than
     LENGTH (4f2fb43).
   - **`strings`** (3): `MID$(a$, n) = a$` (4f2fb43).
   - **`convert`** (3) and **`fsops`** (1): FORMAT$ and MM.INFO(MODIFIED) returned the argument's own string (f74b796).
   - **`errfun`**: "Too many nested SUB/FUN" after ON ERROR SKIP in a nested call's arguments (55c1652).
   - **`math`**: MATH(CRC...) of an empty string, "Not enough memory for 0 bytes" (4f2fb43).
   - **`structarg`**: STRUCT(FIND) with a pattern in a long array (4f2fb43).
   - **`loadfont`**: `LOAD FONT file$` was not in the old firmware (80fb56f, 7bd8ef2).
2. **`sql` and `zipapp`** "hung" because the apps they load (`apps/sql/out/mod/sql.mod`, `apps/zip/out/zip.app`)
   had not been built in `src/picomite`. `run.py` now builds them with the firmware's toolchain, and both pass
   (the 543 KB `sql.mod` included).
3. **`docs/FruitJam.md`** (patch 005) said user PIO programs could run on PIO2. They cannot: I2S audio claims it. The
   resources table now says why no PIO block is left and how to free one (next section).

## Failures that remain

| module | checks | owner | what is going on |
|---|---|---|---|
| `pio` | "one PIO is free for programs" (then `PIO CLEAR 4`: "4 is invalid") | **port, by design** | PIO0 is the USB host: Pico-PIO-USB's TX (5), NRZI decoder (10) and edge detector (17) fill all 32 instructions. PIO1 is the SD card (SDIO, 27 instructions), and PIO2 is I2S audio (8 instructions). I2S fits beside neither, so with the factory options no PIO block is left for the PIO commands. `OPTION SDCARD GP39, GP34, GP35, GP36` (SPI0) followed by a power cycle frees PIO1. Measured on the rig, SPI reads at 590 KB/s and writes at 144 KB/s; SDIO reads at 4403 KB/s and writes at 280 KB/s. SDIO stays the default, and the trade-off is documented in `docs/FruitJam.md`. |
| `flow` | "a loop started again with another counter" (got 333, want 213), then `Next sh`: "Cannot find a matching FOR" | upstream | A FOR restarted with a different array element as its counter before its NEXT runs on with the first. Two FORs that share one NEXT, the first one's variable erased and declared again, lose their FOR. The 3 remaining checks never ran. |
| `threadwait` | 14 ok, then "Nothing to return to" at `If fn(1) = 1 Then Thread Wait Flag fn(14), fn(50) Else ...` | upstream | A THREAD WAIT between THEN and ELSE whose arguments call FUNCTIONs goes back to memory already given back. The remaining checks never ran. |
| `timing` | 22 ok, then "Nothing to return to" at `If condfn() = 1 Then Pause 100 Else ...` | upstream | The same fault with PAUSE between THEN and ELSE, cut short by a SETTICK interrupt. The remaining checks never ran. |
| `longself` (known failure, not red) | 7 of 13: LONGSTRING COPY, BASE64 and AES128 ENCRYPT/DECRYPT CBC/CTR with one array as both source and destination | upstream | They read what they have already written: a copy to itself gives length 0, a too-small destination is not refused, and BASE64/AES give wrong bytes. |

None of the upstream failures is in code the port touches: the patch series changes no file in `core/`. All four are
among the "ten faults of 30 December 2026" that the suite's latest commit checks for. That commit's new checks in
arrays, strings and structarg already pass with 7fb51c9; those in flow, threadwait, timing and longself were not yet
fixed upstream when this run was made. Their labelled
checks are listed in `tests/conformance/xfail.toml`, so a later PicoMite that fixes them is reported as "fixed: take it
off its entry".

## Skipped checks (4)

| module | check | why |
|---|---|---|
| `drawargs` | 3 "pixel fill" | a CMM2-only form of PIXEL |
| `loader` | 19 "the pin it drove is unconfigured" | GP0 is not listed as free: on the Fruit Jam it is btn1/BOOTSEL |
| `services` | 8 "svctest io" | svctest drives GP0-GP4, GP6, GP7 and GP43, and GP0-GP4 are not free on the Fruit Jam |
| `usernn` | 1 "the nn module's files are on the card" | the suite's runner does not send `nn.mod` and its models (about 1 MB from `apps/nn/make.py --ref`); they must already be in `B:/nn` |

## Not applicable (15 modules)

| module(s) | why |
|---|---|
| `args`, `json` | need `JSON$(`, which is in the WebMite builds only (not HDMIUSB) |
| `comms`, `pins`, `pwm`, `spi_after_sd` | drive GP0-GP4, which on the Fruit Jam are btn1/BOOTSEL, the USB host's D+/D- (GP1/GP2), the ESP32-C6's ACK line (GP3) and btn2 (GP4). The station lists only the free header pins: GP6, GP7, GP10, GP40-GP45 |
| `context`, `ttf`, `nn`, `git` | the CMM2's dialect |
| `appnet`, `tftp`, `webclient` | need Wi-Fi; the Fruit Jam's ESP32-C6 is not used by this build |
| `t_bind_p`, `t_pack` | borrowed thread tests for the PC3 build only |

## How it is run

```sh
L="python3 ~/work/carnot/lab_manager/src/lab_client.py"
ALLOC=$($L request affj --owner claude-jasonh-picomite | jq -r .alloc_id)
$L keepalive $ALLOC --max 4h &
scripts/flash_uf2.py --alloc-id $ALLOC build/PicoMite.uf2 --expect 'Keyboard Connected' --expect-timeout 60
tests/conformance/run.py --alloc-id $ALLOC [--only flow,pio] [--tier core,cap] [--no-restart]
```

About 8 minutes for the whole suite. Results go to `build/conformance/results/affj_<time>/`: `SUMMARY.md`,
`result.json`, and `console.log` with everything the board printed.

- `run.py` clones the suite at the pinned commit into `dl/` and copies it to `build/conformance/`. It points the
  suite's firmware root at `src/picomite`, so the borrowed `Testfiles/` and native `apps/` are this tree's, and
  drops the CMM2 tree's borrowed programs. It adds the station profile `tests/conformance/affj.toml` (with
  the lab's power cycle as its `reset`) and appends `tests/conformance/xfail.toml`. It builds the zip and sql apps if
  they are missing, then runs the suite's own `mmct.py run affj`.
- `mmct.py` expects a local serial port (pyserial). `tests/conformance/carnot_serial.py` stands in for pyserial and
  passes the bytes through carnot's serial service on the target manager: a write is a `send_raw`, and a read is an
  `expect` of any bytes with the read's timeout. The service carries latin-1 text both ways, so the suite's XMODEM
  uploads go through unchanged.
- The station profile's `build` is `HDMIUSB`: FRUITJAM is HDMIUSB with `IS_FRUITJAM`, so its keyword surface is
  HDMIUSB's. The capabilities are AUDIO (the factory I2S), VARSFREE and FLASHFREE (it is a lab board).
