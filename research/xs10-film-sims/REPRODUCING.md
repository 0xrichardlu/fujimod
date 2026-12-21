# Reproducing the build

## Inputs

Download the official updates from Fujifilm:

| Update | File | SHA-256 |
| --- | --- | --- |
| X-S10 3.11 | `FWUP0025.DAT` | `141e8c3882dd456d3b954fd1dd3681b86e7d001f617dca2fb8d8dfd4f7eede53` |
| X-S20 3.30 | `FWUP0031.DAT` | `ca1c02452f8eb7763a5a4d2b042665dd10156d63dfa63b8da316e0385889ea8b` |

You also need Python 3.14 and `clang` with the ARM target, for the hooks.

## Steps

From this directory:

```sh
python prepare.py --xs10 PATH/FWUP0025.DAT --xs20 PATH/FWUP0031.DAT
python records.py
python xs10_icons.py
python xs10_names.py
python xs10_colour.py
python xs10_patch.py
```

Every script accepts `--build DIR`; the default is `build/` here. Then, from the
repository root:

```sh
cargo run --locked --release -p fujimod-firmware --bin fujimod-firmware-patch -- \
  --input PATH/FWUP0025.DAT --output FWUP0025.DAT \
  --edits research/xs10-film-sims/build/xs10-patch.json \
  --edits research/xs10-film-sims/build/xs10-names.json \
  --replace-stream 0x1800274=research/xs10-film-sims/build/s03-nnra.bin \
  --load-address 0xb40274=0x38e7000
```

The output's SHA-256 is
`ab6c5e7e2494d7bc18b1b34c56e66c04f0922001203c2f94c46eb33e84d70b3c`. That is the
build tested on a camera (v6 in [VALIDATION.md](VALIDATION.md)).

The s00 stream no longer fits its slot when its original matches are kept. The
patch command then encodes it afresh and prints `(encoded afresh)`.

## Diagnostic builds

`python xs10_patch.py --diag` writes `xs10-patch-diag.json`. In that build, six
stock films (Astia, Velvia, Classic Chrome, Pro Neg Hi, Pro Neg Std and Eterna) are
rendered through the Classic Neg path, and each carries one group of the NN/RA
overrides. Shooting them in turn shows which group a fault comes from. It changes how
those stock films look, so use it only for bisection.
