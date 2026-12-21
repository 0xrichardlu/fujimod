# Validation

## Emulator

The production patch was applied to the emulated X-S10 3.11 as memory pokes, since
the emulator loads only the stock update. Both films were then selected, and the
configuration reads of the Classic Neg builder were traced. These were compared
with the X-S20 3.30 builder's reads for NN and RA. Every value matched, with two
exceptions:

- the camera-specific tuning offsets
- the 8-byte map `0xa4af`

The curve-fetch hook fired for the new curve ids.

## Camera

All tests used one X-S10 on 3.11, with the stock update on the same card for
recovery.

| Build | Result |
| --- | --- |
| v1 | Films selectable; colours were Provia's (enum rejected by the validator). |
| v2–v5 | NN and RA produced all-black frames; Classic Neg was normal. |
| diag1–2 | Bisection by override group. Matrix, g/f tables, tone chain and curves were each normal; the group of index bytes, records, 8-byte record and cfg `0x20cf0` was black. |
| diag3 | Each item of that group alone. Only cfg `0x20cf0` (Pro Neg Hi's arm) was black. |
| v6 | cfg `0x20cf0` kept at Classic Neg's value. NN and RA render normally, and the stock films are unchanged. SHA-256 `ab6c5e7e…`. |

In v6, NN renders warmer and amber in the highlights, with softer contrast than
Classic Neg. RA renders more neutral and clean. No reference body was available
for a side-by-side comparison of the same scene.

## Known gaps

- cfg `0x20cf0` keeps Classic Neg's value, as described in
  [PORTING.md](PORTING.md). What the X-S20 does with the values `2` and `3` is not
  known.
- EXIF records NN and RA shots as Classic Neg (film mode `0x800`). Downstream
  they run as Classic Neg.
- Not tested: in-camera RAW conversion with NN/RA; settings backup and restore;
  custom settings slots that store NN/RA.

## Safety

- Keep the stock `FWUP0025.DAT` on the card, so you can reflash it.
- Do not interrupt an update.
