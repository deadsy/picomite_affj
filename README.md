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


