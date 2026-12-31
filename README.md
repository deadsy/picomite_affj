# PicoMite ported to the Adafruit Fruit Jam (AFFJ)

 * PicoMite on the [Adafruit Fruit Jam](https://www.adafruit.com/product/6200) RP2350 based computer.
 * Picomite is https://github.com/UKTailwind/PicoMite (pinned in `src/Makefile`)
 * See `docs/spec.md` for the goals and `CLAUDE.md` for the layout.
 * The port is a patch series in `src/patches/`.
 * The variant is described in patch 005's `docs/FruitJam.md`.

## Features
 * DVI Display Output
 * USB HID Keyboard/Mouse Input
 * I2S DAC output
 * SD Card Support

## How to Build
 * "make" -> builds picomite firmware (build/PicoMite.uf2, needs pico sdk and tools)

## Dependencies
 * pico sdk and tools - see https://github.com/deadsy/picox

## Conformance Testing
 * The [MMBasic conformance suite](https://github.com/UKTailwind/mmbasic-conformance) (`d585d00`, 30 Dec 2026) was
   run on a Fruit Jam in the lab with `tests/conformance/run.py`. The full report is in `docs/conformance.md`.
 * Result: of 96 modules run, 91 pass, 1 fails only on known checks, and 4 are red; 15 are not applicable.
   2407 checks pass, 0 fail outside the known list, 9 are known failures, and 4 are skipped.
 * Only one failure is the port's: `pio`. The USB host (PIO-USB), the SDIO card and I2S audio use all three PIO
   blocks, so BASIC's PIO commands have none with the factory options. `OPTION SDCARD GP39, GP34, GP35, GP36` frees
   PIO1, but SD reads are then about 7x slower (`docs/FruitJam.md`).
 * `flow`, `threadwait`, `timing` and `longself` hit MMBasic interpreter faults that upstream has not yet fixed
   (the suite added their checks on 30 Dec 2026). The port does not touch that code.
 * The run moved the upstream pin from `abe71fe` to `7fb51c9`, which fixed 67 of the 76 failures seen on the old
   pin. It also corrected the PIO resources section of `docs/FruitJam.md`.
 * Not applicable: Wi-Fi and `JSON$` (not in this build), CMM2-only modules, and pin tests that need GP0-GP4, which
   are buttons and USB on the Fruit Jam.


