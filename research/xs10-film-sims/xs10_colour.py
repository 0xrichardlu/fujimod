"""Derive the NN/RA colour data for the X-S10 3.11 patch from X-S20 3.30 .

Both films run on the X-S10's Classic Neg path (the hooks read the source film). Every
film-dependent value that path reads is replaced by the value the X-S20 reads for NN/RA at
the same place in its own builder, so the parameters equal the official ones:

* overrides: X cfg offset -> (NN byte, RA byte), served by the getter hook under the flag.
  - "pairs": X-S10 CN offset <-> X-S20 NN / RA offsets, from aligning the per-site cfg read
    sequences of both cameras' builders (emulator traces: X-S10 CN vs X-S20 CN/NN/RA).
  - tone chain (d -> b -> a -> curve ids, c), g/f: film-indexed ROM tables of cfg offsets
    that have the same layout in both firmwares; NN/RA rows are followed statically.
* vblob: X-S20 cfg windows (RA-only data) served at virtual offsets VBASE.. under the flag.
* curves: tone-curve records (type, id) the NN/RA ids need that the X-S10 lacks or differs on.
* table_a: records of the f/g id table (0x4c bytes) the X-S10 lacks (ids 0x1b..0x21).
* ra_6x19 / ra_22962: X-S20 RA-only offset tables, rewritten to virtual offsets.

Output: xs10-colour.json (+ .bin blobs), read by xs10_patch.py.
"""

import json
import struct

from inputs import build_dir, read

BUILD = build_dir()
M = read(BUILD, "xs10-code.bin")  # X-S10 code image (s00 @ 0x1021000, s01 @ 0x1eaf000)
Z0 = read(BUILD, "xs20-s00.bin")  # X-S20 s00 (file offsets)
Z1 = read(BUILD, "xs20-s01.bin")  # X-S20 s01 @ 0x291b000
CX = read(BUILD, "cfg-xs10.bin")
CZ = read(BUILD, "cfg-xs20.bin")
Z1_BASE = 0x291B000


def xa(addr: int, n: int) -> list[int]:
    return list(struct.unpack_from(f"<{n}I", M, addr))


def za(addr: int, n: int) -> list[int]:
    return list(struct.unpack_from(f"<{n}I", Z1, addr - Z1_BASE))


ovr = {}  # x offset -> [nn, ra]  (None = keep X value)
why = {}


def set_ovr(xo: int, film: str, value: int, reason: str) -> None:
    k = 0 if film == "NN" else 1
    cur = ovr.setdefault(xo, [None, None])
    if cur[k] is not None and cur[k] != value:
        raise SystemExit(
            f"conflict at {xo:#x} {film}: {cur[k]:#x} vs {value:#x} ({why[xo]} / {reason})"
        )
    cur[k] = value
    why.setdefault(xo, reason)


# ------------------------------------------------------------------ aligned pairs
# (X CN offset, length, X-S20 CN offset, NN offset, RA offset); X-S20 CN data equals X-S10's.
PAIRS = [
    (
        0xA156,
        18,
        0xAAD6,
        0xAB54,
        0xAB78,
        "9 x u16 film matrix (X 0x2138e8c.. / Z 0x2e973b4..)",
    ),
    (
        0xA468,
        8,
        0xAEE8,
        0xAEF8,
        0x343A,
        "8-byte record of map 0xa4af (X 0x2132c80.. / Z 0x149484c)",
    ),
    (0xA2C5, 1, 0xAC45, 0xAC47, 0xAC48, "map index (X 0x2138dc0 / Z 0x2e972f0)"),
    (0xADE7, 1, 0xB997, 0xB999, 0xB99A, "map index (X 0x2133d88 / Z 0x2e914c0)"),
    (0xB17F, 1, 0xBEFF, 0xBF01, 0xBF02, "map index (X 0x2133478 / Z 0x2e9097c)"),
    (0xAE01, 1, 0xB9B6, 0xB9B8, 0xB9B9, "film byte (X 0x2133da0 / Z 0x2e914d8)"),
    (0x20CF0, 1, 0x1FDDD, 0x1FDDF, 0x22992, "J film byte (X 0x2137eb8 / Z 0x2e95194)"),
]
for xo, n, zc, zn, zr, reason in PAIRS:
    for i in range(n):
        if CX[xo + i] != CZ[zc + i]:
            print(
                f"note: X {xo + i:#x}={CX[xo + i]:#x} differs from X-S20 CN {zc + i:#x}={CZ[zc + i]:#x}"
            )
        set_ovr(xo + i, "NN", CZ[zn + i], reason)
        set_ovr(xo + i, "RA", CZ[zr + i], reason)

# ------------------------------------------------------------------ tone chain
X_CN_COL, Z_COL = 10, {"NN": 12, "RA": 13}  # 16-column (X) / 20-column (Z) film tables
XD = [
    0x2650CB8,
    0x2650DF8,
    0x2652088,
    0x2652308,
    0x26521C8,
    0x2650F38,
    0x26511B8,
    0x2651078,
]
ZD = [
    0x338E9C8,
    0x338EB58,
    0x338FF38,
    0x3390258,
    0x33900C8,
    0x338ECE8,
    0x338F008,
    0x338EE78,
]
XB, ZB, NB = 0x26508D8, 0x338E5E8, 248
XAA, ZAA, NA = 0x264FAF4, 0x338D800, 889
XC = [0x26512F8, 0x265165C, 0x26519C0, 0x2651D24]
ZC = [0x338F198, 0x338F500, 0x338F868, 0x338FBD0]
ids = {"NN": set(), "RA": set()}


def same_layout(xb: int, zb: int, n: int) -> bool:
    A, B = xa(xb, n), za(zb, n)
    return all(a - A[0] == b - B[0] for a, b in zip(A, B, strict=True))


assert same_layout(XB, ZB, NB) and same_layout(XAA, ZAA, NA)
for film, zcol in Z_COL.items():
    xs = set()
    for xb, zb in zip(XD, ZD, strict=True):
        A, B = xa(xb, 80), za(zb, 100)
        for r in range(5):
            set_ovr(A[r * 16 + X_CN_COL], film, CZ[B[r * 20 + zcol]], "tone d")
            xs.add(CZ[B[r * 20 + zcol]])
    A, B = xa(XB, NB), za(ZB, NB)
    ps = set()
    for x in xs - {0}:
        for h in range(2):
            for g in range(4):
                i = (x - 1) * 4 + g + h * 124
                set_ovr(A[i], film, CZ[B[i]], "tone b")
                ps.add(CZ[B[i]])
    A, B = xa(XAA, NA), za(ZAA, NA)
    for p in ps - {0}:
        for lvl in range(7):
            i = (p - 1) * 7 + lvl
            set_ovr(A[i], film, CZ[B[i]], "tone a")
            ids[film].add(CZ[B[i]])
    for xc, zc in zip(XC, ZC, strict=True):
        A, B = xa(xc, 217), za(zc, 217)
        for x in xs - {0}:
            for lvl in range(7):
                i = (x - 1) * 7 + lvl
                set_ovr(A[i], film, CZ[B[i]], "tone c")

# ------------------------------------------------------------------ g / f
XG, ZG = 0x2655210, 0x3399350  # 5 x 18 (X, CN col 7) / 5 x 22 (Z: NN col 9, RA col 10)
XF, ZF = 0x2654B80, 0x3398CC0  # 420 = 60 rows x 7, same layout
assert same_layout(XF, ZF, 420)
G = xa(XG, 90)
ZGA = za(ZG, 110)
fids = {"NN": set(), "RA": set()}
for film, zcol in (("NN", 9), ("RA", 10)):
    for r in range(5):
        for k in range(3):
            v = CZ[ZGA[r * 22 + zcol] + k]
            set_ovr(G[r * 18 + 7] + k, film, v, "g")
            fids[film].add(v)
    A, B = xa(XF, 420), za(ZF, 420)
    for v in fids[film]:
        for lvl in range(7):
            i = (v - 1) * 7 + lvl
            set_ovr(A[i], film, CZ[B[i]], "f")

# ------------------------------------------------------------------ id table A (0x4c records)
XTA, XTA_N = 0x1794614, struct.unpack_from("<I", M, 0x17A344C)[0]
ZTA = 0xB02978
xrec = {
    struct.unpack_from("<I", M, XTA + 0x4C * i)[0]: M[
        XTA + 0x4C * i : XTA + 0x4C * (i + 1)
    ]
    for i in range(XTA_N)
}
zrec = {}
for i in range(64):
    r = Z0[ZTA + 0x4C * i : ZTA + 0x4C * (i + 1)]
    rid = struct.unpack_from("<I", r)[0]
    if rid in zrec or rid > 0x100:
        break
    zrec[rid] = r
assert all(zrec[k] == v for k, v in xrec.items())
table_a_new = [zrec[k] for k in sorted(zrec) if k not in xrec]

# ------------------------------------------------------------------ curves (0x54 records)
XT = {
    1: (0x1797E30, 0x17A3458),
    3: (0x1799E04, 0x17A345C),
    2: (0x179BDD8, 0x17A3460),
    0: (0x179F2AC, 0x17A3464),
}
ZT = {1: 0xB063A8, 3: 0xB08C58, 2: 0xB0B508, 0: 0xB0F8A0}
ZN = dict(zip((1, 3, 2, 0), struct.unpack_from("<4I", Z0, 0xB14B08), strict=True))


def recs(buf: bytes, base: int, n: int) -> dict[int, bytes]:
    return {
        struct.unpack_from("<I", buf, base + 0x54 * i)[0]: buf[
            base + 0x54 * i + 4 : base + 0x54 * (i + 1)
        ]
        for i in range(n)
    }


curves = {}
for t in (0, 1, 2, 3):
    xr = recs(M, XT[t][0], struct.unpack_from("<I", M, XT[t][1])[0])
    zr = recs(Z0, ZT[t], ZN[t])
    assert xr[0] == zr[0]
    for cid in sorted(ids["NN"] | ids["RA"]):
        if cid in zr and xr.get(cid) != zr[cid]:
            curves[(t, cid)] = zr[cid]
        elif cid not in zr and cid in xr and xr[cid] != zr[0]:
            curves[(t, cid)] = zr[0]  # X-S20 falls back to record 0 for ids it lacks

# ------------------------------------------------------------------ RA-only tables -> virtual offsets
VBASE = 0x24000  # blank in the X-S10 cfg (0x24000..0x28fff)
assert not any(CX[VBASE : VBASE + 0x5000])
RA_6X19 = za(0x3398378, 594)  # 9 selectors x (6 rows x 11 offsets)
RA_22962 = za(0x3397780, 24)  # 4 selectors x 6 u16 offsets
need = set()
for i, o in enumerate(RA_6X19):
    need.update((o, o + 1) if i % 11 >= 3 else (o,))
for o in RA_22962:
    need.update((o, o + 1))
windows = []
for o in sorted(need):
    if windows and o <= windows[-1][1] + 16:
        windows[-1][1] = max(windows[-1][1], o)
    else:
        windows.append([o, o])
vmap, vblob = {}, bytearray()
for lo, hi in windows:
    for o in range(lo, hi + 1):
        vmap[o] = VBASE + len(vblob)
        vblob.append(CZ[o])

out = {
    "overrides": [
        e
        for e in sorted(
            [
                xo,
                v[0] if v[0] is not None else CX[xo],
                v[1] if v[1] is not None else CX[xo],
            ]
            for xo, v in ovr.items()
        )
        if e[1:] != [CX[e[0]]] * 2
    ],
    "override_kind": {f"{xo:#x}": why[xo] for xo in ovr},
    "vbase": VBASE,
    "vblob": "xs10-colour-vblob.bin",
    "curves": "xs10-colour-curves.bin",
    "curve_keys": [[t, cid] for t, cid in sorted(curves)],
    "table_a_new": "xs10-colour-table-a.bin",
    "table_a_count": XTA_N + len(table_a_new),
    "ra_6x19": [vmap[o] for o in RA_6X19],
    "ra_22962": [vmap[o] for o in RA_22962],
    "ra_2255b": CZ[0x2255B],
}
(BUILD / out["vblob"]).write_bytes(bytes(vblob))
bodies = sorted(set(curves.values()))
out["curve_body_index"] = [bodies.index(curves[k]) for k in sorted(curves)]
(BUILD / out["curves"]).write_bytes(b"".join(bodies))
(BUILD / out["table_a_new"]).write_bytes(b"".join(table_a_new))
(BUILD / "xs10-colour.json").write_text(json.dumps(out, indent=1))
changed = len(out["overrides"])
print(
    f"overrides {len(ovr)} ({changed} change a value), curves {len(curves)}, table A +{len(table_a_new)}, vblob {len(vblob)} bytes in {len(windows)} windows"
)
print("NN ids", sorted(hex(i) for i in ids["NN"]))
print("RA ids", sorted(hex(i) for i in ids["RA"]))
