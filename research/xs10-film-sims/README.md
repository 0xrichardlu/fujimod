# Nostalgic Neg and Reala Ace on the X-S10 3.11

This directory holds the generators for a research build of the X-S10 3.11 update
(`FWUP0025.DAT`). The build adds two film simulations, **Nostalgic Neg** (NN) and
**Reala Ace** (RA), as new menu entries. Their colour parameters come from the
X-S20 3.30 update (`FWUP0031.DAT`), which ships both films.

It is a research contribution, not an endorsed camera modification. Flashing a
modified update can leave a camera unusable. Read [VALIDATION.md](VALIDATION.md)
and keep the stock update at hand before trying it.

## What is included

- `prepare.py` checks both official updates by SHA-256 and derives every
  intermediate from them: decoded streams, the X-S10 code image and both
  configuration blocks.
- The generators, run in this order:
  - `records.py`: film records.
  - `xs10_icons.py`: menu icons.
  - `xs10_names.py`: names and descriptions in all 35 message banks.
  - `xs10_colour.py`: colour data aligned from the X-S20.
  - `xs10_patch.py`: menu, conversion and availability rows, the ARM hooks, and
    the override tables.
- `armasm.py`: assembles hook snippets with `clang`.
- `audit-public.py` and its test: they keep this directory free of derived data.

No DAT, decoded stream, code image, configuration block, extracted colour table,
icon or photograph is included. Readers supply the two official updates. Every
output goes to `build/`, which Git ignores. The update is written by
`fujimod-firmware-patch` (`crates/firmware`).

## Read next

1. [Reproduce the build](REPRODUCING.md).
2. [How the port works](PORTING.md).
3. [What was validated, and known gaps](VALIDATION.md).
