# PicoMite ported to the Adafruit Fruit Jam (AFFJ)

 * Upstream: https://github.com/UKTailwind/PicoMite (pinned in `src/Makefile`)
 * Spec: `docs/spec.md`
 * The port is a patch series in `src/patches/`. The variant is described in patch 005's `docs/FruitJam.md`.

```sh
make                                   # -> build/PicoMite.uf2 (COMPILE=FRUITJAM)
scripts/flash_uf2.py --alloc-id <id> build/PicoMite.uf2
tests/smoke.py --alloc-id <id>         # checks on the carnot lab rig
```
