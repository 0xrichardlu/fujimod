# How the port works

All addresses are X-S10 3.11 RAM addresses unless marked otherwise. Offsets written
`cfg 0x…` are into the configuration block at decoded-DAT offset `0xc0274`.

## Menu, names and icons

- The film menu list and its records are moved into a zero data cave at the end
  of s00 (`0x17be740..0x17c53b0`). The new records are copies of Classic Neg's,
  with new values `0x18`/`0x19` and new message and icon ids.
- The film converter (`0x14e4c44`) gets one row per film. Each row maps the menu
  value to the imaging enum (`0x15` NN, `0x16` RA, as in X-S20 numbering) and to
  the PTP code (`0x13`/`0x14`).
- Names and short descriptions are written into all 35 message banks. They reuse
  message ids that the one-slot X-S10 never shows.
- Icons come from the X-S20 3.30 resources. They overwrite the graphics of
  optical-viewfinder lens-frame icons, which the X-S10 cannot show. The s03
  stream keeps its size.

## Getting the films into the image pipeline

The imaging code validates the film enum at `0x12cad14`. It passes `0..0x14` and
`0xff` and turns anything else into `0` (Provia). The X-S10 also has no imaging
tables for enums `0x15`/`0x16`. So both films run on Classic Neg's path (`0x13`):

- The film-switch entry (`0x214572c`) and the sync call site (`0x12cef6c`) both
  map NN/RA to Classic Neg before validation.
- The original film is kept in the source-film byte of the static settings
  structure (`0x2925b7c + 0x79`). Every hook selects its NN or RA data from that
  byte, through per-film tables placed in the cave:
  - `COLT`: the override column.
  - `CURT`: whether the X-S20 curves are used.
  - `RAT`: RA-only hooks.

## Colour data

`xs10_colour.py` aligns the X-S10 Classic Neg builder with the X-S20 builder for
Classic Neg, NN and RA. It pairs each film-dependent configuration read on the
X-S10 with the read at the same place on the X-S20. A configuration getter hook
then serves the X-S20's NN or RA byte at that offset. The overrides cover:

- **Index bytes.** The colour matrix index (cfg `0xa2c5`, 18-byte records), the
  48-byte (`0xade7`) and 24-byte (`0xb17f`) record indices, and the records they
  select.
- **The tone chain.** Film-indexed tables lead through to tone-curve ids. The g/f
  tables have the same layout in both updates, so the NN/RA rows are followed
  statically. Curve records the X-S10 lacks are placed in the s00 cave and served
  by a curve-fetch hook.
- **The 8-byte record** of map `0xa4af`.
- **RA-only data.** These are X-S20 code paths gated on RA:
  - a 12-entry vector
  - a 6×19 offset set
  - a 6-entry u16 table
  - one extra byte (cfg `0x2255b` on the X-S20)

  Hooks serve them from a window of X-S20 configuration data, at virtual offsets.

### The film byte at cfg `0x20cf0`

The X-S20 sets this byte to `2` for NN and `3` for RA. The X-S10 reads it at
`0x2137eb8` into byte `+0x14` of its imaging parameter block. Every stock X-S10
film uses `0` or `1` there, and the values `2` and `3` produce **all-black
frames**. On the camera, overriding only this byte was enough to turn a stock
film black (see [VALIDATION.md](VALIDATION.md)). The build keeps Classic Neg's
value `0` for both films. This is the one parameter that differs from the X-S20.

## Re-encoding s00

The hooks, override tables and curve bodies grow s00's decoded data. Once the
original matches are retained, the stream no longer fits before s01. The firmware
crate's `encode` chooses tokens afresh by an optimal parse. Like stock streams, it
uses no overlapping back references, and every token lies inside its 0x4000-byte
page.
