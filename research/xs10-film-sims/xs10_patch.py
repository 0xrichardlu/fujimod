"""Build the X-S10 3.11 NN/RA patch set (emulator addresses + cfg offsets).

usage: python xs10_patch.py [--build DIR] [--diag]

Menu list/record relocation, conversion rows, availability rows, hooks and the NN/RA
colour data. Reads the build directory's code image and the outputs of records.py,
xs10_icons.py and xs10_colour.py. Output: xs10-patch.json in the build directory.
"""

import json
import struct
import sys

from armasm import assemble
from inputs import build_dir, read

BUILD = build_dir()
# --diag: on-camera bisection build (stock colour films become CN + one override group).
# Written to xs10-patch-diag.json.
DIAG = "--diag" in sys.argv
X = bytearray(read(BUILD, "xs10-code.bin"))


def u32(a: int) -> int:
    return int(struct.unpack_from("<I", X, a)[0])


edits = []  # (emu address, old bytes, new bytes, reason)


def put(addr: int, new: bytes | bytearray, reason: str) -> None:
    old = bytes(X[addr : addr + len(new)])
    edits.append({
        "address": addr,
        "old": old.hex(),
        "new": bytes(new).hex(),
        "reason": reason,
    })


# ---------------------------------------------------------------- caves
DATA_CAVE = 0x17BE740  # zero data cave (0x17be735..0x17c53b0)
CODE_CAVE = 0x13FB3C0  # zero gap in code (0x13fb3b4, 0xc4c bytes)
assert X[DATA_CAVE : DATA_CAVE + 0x3000] == b"\0" * 0x3000
assert X[CODE_CAVE : CODE_CAVE + 0x100] == b"\0" * 0x100
cave = DATA_CAVE
CAVE_END = 0x17C53B0


def alloc(n: int) -> int:
    global cave
    a = cave
    cave = (cave + n + 15) & ~15
    return a


NN_VALUE, RA_VALUE = 0x18, 0x19  # new menu/list values (unused in col0/col1)
NN_ENUM, RA_ENUM = 0x15, 0x16  # imaging enums (X-S20 / GFX numbering)
NN_PTP, RA_PTP = 0x13, 0x14
CN_VALUE, CN_ENUM = (
    0xF,
    0x13,
)  # menu values are conversion-table ROW POSITIONS (converter src 0)
# Message IDs reused for names: the X-S10 has one card slot, so these slot-1/2 messages never show.
NN_NAME, NN_DESC, RA_NAME, RA_DESC, EMPTY_MSG = 0x399, 0x39A, 0x39B, 0x39C, 0x340

# ---------------------------------------------------------------- menus
ICONS = json.loads((BUILD / "xs10-icons.json").read_text())  # from xs10_icons.py
DESCS = [0x150F850, 0x152A720, 0x153C7C0, 0x153C7E0]
relocated = {}
for d in DESCS:
    assert u32(d + 4) == 0x446, hex(d)
    lst, recs = u32(d + 0x14), u32(d + 0x18)
    if (lst, recs) not in relocated:
        entries = []
        p = lst
        while u32(p) != 0x7FFFFFFE:
            entries.append((u32(p), u32(p + 4)))
            p += 8
        records = [
            bytes(X[recs + 0x30 * i : recs + 0x30 * (i + 1)])
            for i in range(len(entries))
        ]
        i = [v for v, _ in entries].index(CN_VALUE)
        assert entries[i][1] == 0
        entries[i + 1 : i + 1] = [(NN_VALUE, 0), (RA_VALUE, 0)]

        def renamed(rec: bytes, name: int, desc: int, film: str) -> bytes:
            f = list(struct.unpack("<12I", rec))
            if f[2] == 0xBAE:  # name / short desc / info name / long desc
                assert f[3] == 0xB73 and f[7] == 0xCCF and f[10:12] == [0xCD0, 0xCD1], [
                    hex(x) for x in f
                ]
                f[2], f[3], f[7], f[10], f[11] = name, desc, name, desc, EMPTY_MSG
            # icons (xs10_icons.py): [1] value, [4] film or quick-menu, [6] overlay, [8] image
            new = ICONS["new"][film]
            for slot, roles in (
                (1, ("value",)),
                (4, ("film", "quick")),
                (6, ("overlay",)),
                (8, ("image",)),
            ):
                for role in roles:
                    if f[slot] == 0xFF000000 | ICONS["cn"][role]:
                        f[slot] = 0xFF000000 | new[role]
            assert not {x & 0xFFFF for x in f if x >> 16 == 0xFF00} & set(
                ICONS["cn"].values()
            ), [hex(x) for x in f]
            return struct.pack("<12I", *f)

        records[i + 1 : i + 1] = [
            renamed(records[i], NN_NAME, NN_DESC, "NN"),
            renamed(records[i], RA_NAME, RA_DESC, "RA"),
        ]
        tail = bytes(X[p : p + 8])  # terminator pair
        nl = alloc(8 * len(entries) + 8)
        put(
            nl,
            b"".join(struct.pack("<II", *e) for e in entries) + tail,
            f"film list for {hex(d)}",
        )
        nr = alloc(0x30 * len(records))
        put(nr, b"".join(records), f"film records for {hex(d)}")
        relocated[(lst, recs)] = (nl, nr)
    nl, nr = relocated[(lst, recs)]
    put(
        d + 0x14,
        struct.pack("<II", nl, nr),
        f"descriptor {hex(d)} -> relocated list/records",
    )

# ---------------------------------------------------------------- conversion table
CONV = 0x14E4C44
rows = []
p = CONV
while u32(p) != 0xFFFF:
    rows.append(struct.unpack_from("<4I", X, p))
    p += 16
end_row = bytes(X[p : p + 16])
# Menu value v selects row POSITION v (converter src column 0). AUTO (value 0x17) is the
# last row, so NN/RA are appended after it at positions 0x18/0x19.
assert len(rows) == NN_VALUE and rows[-1][2] == 0xFF and rows[CN_VALUE][2] == CN_ENUM
assert not {NN_VALUE, RA_VALUE, NN_VALUE + 1, RA_VALUE + 1} & (
    {r[0] for r in rows} | {r[1] for r in rows}
)
rows += [
    (NN_VALUE + 1, NN_VALUE, NN_ENUM, NN_PTP),
    (RA_VALUE + 1, RA_VALUE, RA_ENUM, RA_PTP),
]
nc = alloc(16 * len(rows) + 16)
put(
    nc,
    b"".join(struct.pack("<4I", *r) for r in rows) + end_row,
    "conversion table + NN/RA rows",
)
ptrs = [a for a in range(0x1789F98, 0x1789FBC, 4)]
assert all(u32(a) == CONV for a in ptrs)
for a in ptrs:
    put(a, struct.pack("<I", nc), "conversion table pointer")

# ---------------------------------------------------------------- availability rows
AV_ENTRY, AV_ROWS, STRIDE = 0x141AF98, 0x141E2F8, 28
assert struct.unpack_from("<HBBI", X, AV_ENTRY) == (0x446, 0, 0, AV_ROWS)
av = []
p = AV_ROWS
while True:
    av.append(bytes(X[p : p + STRIDE]))
    if u32(p) == 0x7FFFFFFE:
        break
    p += STRIDE
cn_row = next(r for r in av if struct.unpack_from("<I", r)[0] == CN_ENUM)
av[-1:-1] = [struct.pack("<I", e) + cn_row[4:] for e in (NN_ENUM, RA_ENUM)]
na = alloc(STRIDE * len(av))
put(na, b"".join(av), "availability rows + NN/RA (copied from CN)")
put(AV_ENTRY + 4, struct.pack("<I", na), "availability rows pointer")

# ---------------------------------------------------------------- hooks
CFG_RAM = 0x45E8000
# The NN/RA selection is read where the firmware keeps it: the film byte (+0x79) of the
# static settings source struct 0x2925b7c, which the settings sync reads (r5 there; the
# address is taken absolutely by the firmware). 0x15 = NN, 0x16 = RA. Nothing is written
# to the configuration block.
SRC_FILM = 0x2925B7C + 0x79
SWITCH, BUILDER_CALL = 0x214572C, 0x2146B1C
GETTER_LDRB = 0x128DFC0
assert u32(BUILDER_CALL - 4) == 0xE284005A  # add r0, r4, #0x5a
assert u32(GETTER_LDRB) == 0xE7D40000 and u32(GETTER_LDRB + 4) == 0xE8BD8830


def b(src: int, dst: int, link: bool = False) -> int:
    return (0xEB000000 if link else 0xEA000000) | (((dst - (src + 8)) >> 2) & 0xFFFFFF)


def ldr_lit(rd: int, at: int, lit: int) -> int:
    off = lit - (at + 8)
    assert 0 <= off < 4096
    return 0xE59F0000 | (rd << 12) | off


# HOOK1: r1 = film enum at the film switch. NN/RA never reach it as 0x15/0x16 (the settings
# sync below hands them over as CN); they are still mapped to CN here, in case.
H1 = CODE_CAVE + 0x840
assert X[H1 : H1 + 0x80] == b"\0" * 0x80
h1 = assemble(f"""
    cmp r1, #{NN_ENUM}
    cmpne r1, #{RA_ENUM}
    moveq r1, #{CN_ENUM}
    str fp, [sp, #-4]!
    ldr pc, ={SWITCH + 4:#x}
""")
# The switch is reached from the capture builder (0x2146b1c) and from the live-view/preview
# wrapper 0x2145c90, so its entry is hooked rather than one call site.
assert u32(SWITCH) == 0xE52DB004
put(H1, h1, "hook1: film switch, NN/RA -> CN")

# HOOK2: r0 = cfg offset, r4 = cfg base, lr = getter tail. Under flag 1/2 (NN/RA on the CN
# path) the byte comes from the X-S20 data derived in xs10_colour.py: a virtual window of
# X-S20 cfg bytes at VBASE.., else a sorted override table (offset -> NN byte, RA byte).
COLOUR = json.loads((BUILD / "xs10-colour.json").read_text())
OVR = COLOUR["overrides"]
# Record bytes the index overrides select for NN/RA: served by the getter hook under the flag
# instead of written into the cfg area (only NN/RA select these records).
_ov = {o: (n, r) for o, n, r in OVR}
for w in json.loads((BUILD / "record-writes.json").read_text()):
    for k, (ob, nb) in enumerate(
        zip(bytes.fromhex(w["old"]), bytes.fromhex(w["new"]), strict=True)
    ):
        o = w["cfg_offset"] + k
        if nb == ob:
            continue
        assert o not in _ov, hex(o)
        _ov[o] = (nb, nb)
OVR = sorted([o, n, r] for o, (n, r) in _ov.items())
H2 = CODE_CAVE + 0x40
assert X[H2 : H2 + 0x1C0] == b"\0" * 0x1C0


def built(name: str) -> bytes:
    return (BUILD / name).read_bytes()


def place(data: bytes, reason: str) -> int:
    a = alloc(len(data))
    put(a, data, reason)
    return a


vblob = built(COLOUR["vblob"])
VBLOB = place(vblob, "X-S20 cfg window served at virtual offsets (RA-only tables)")
OKEYS = place(
    b"".join(struct.pack("<I", o) for o, _, _ in OVR),
    "override keys (sorted cfg offsets)",
)
KIND = COLOUR["override_kind"]
CXB = (BUILD / "cfg-xs10.bin").read_bytes()


def tone(o: int) -> bool:
    return str(KIND.get(f"{o:#x}", "record")).startswith("tone")


# Finer kinds for the indexed records: the index byte and the records it selects.
IDXREC = {0xA2C5: (0xA07E, 18), 0xADE7: (0xA4E0, 48), 0xB17F: (0xAF38, 24)}


def kind(o: int) -> str:
    if o in IDXREC:
        return f"idx {o:#x}"
    for i, (base, st) in IDXREC.items():
        if base + st <= o < base + 40 * st and KIND.get(f"{o:#x}") is None:
            return f"idx {i:#x}"
    return str(KIND.get(f"{o:#x}", "record")).split(" (")[0]


# Arms: (source film enum, override kinds taken (None = all), values from RA?, curves, RA hooks).
# Production: NN and RA. --diag: stock colour films become CN with NN subsets (bisection).
# The J byte (cfg 0x20cf0, read at 0x2137eb8 into parameter block +0x14) is 2 for NN and 3
# for RA on the X-S20; the X-S10 only ever uses 0/1 there and turns 2/3 into black frames
# (camera bisection, diag3), so NN/RA keep CN's value. Everything else is the X-S20's.
ALL = {kind(o) for o, _, _ in OVR} - {"J film byte"}
ARMS = [(NN_ENUM, ALL, False, 1, 0), (RA_ENUM, ALL, True, 1, 2)]
if DIAG:
    ARMS += [
        (0x01, {"idx 0xa2c5"}, False, 0, 0),  # Astia: matrix index + record
        (0x03, {"idx 0xade7"}, False, 0, 0),  # Velvia: 48-byte record index + record
        (
            0x0D,
            {"idx 0xb17f"},
            False,
            0,
            0,
        ),  # Classic Chrome: 24-byte record index + records
        (0x0C, {"J film byte"}, False, 0, 0),  # Pro Neg Hi: J byte
        (
            0x0B,
            {"8-byte record of map 0xa4af"},
            False,
            0,
            0,
        ),  # Pro Neg Std: 8-byte record
        (
            0x12,
            {"idx 0xb17f"},
            True,
            0,
            0,
        ),  # Eterna: RA's 24-byte record index + records
    ]
NCOL = len(ARMS)
COLT, CURT, RAT = bytearray(24), bytearray(24), bytearray(24)
for k, (e, _kinds, _ra, cur, rah) in enumerate(ARMS):
    COLT[e], CURT[e], RAT[e] = k + 1, cur, rah
vals = []
for o, n, r in OVR:
    for _e, kinds, ra, _cur, _rah in ARMS:
        vals.append((r if ra else n) if kinds is None or kind(o) in kinds else CXB[o])
OVALS = place(bytes(vals), "override values (one column per arm)")
COLT = place(bytes(COLT), "film enum -> override column + 1")
CURT = place(bytes(CURT), "film enum -> X-S20 curves")
RAT = place(bytes(RAT), "film enum -> RA-only hooks (2)")
h2 = assemble(f"""
    ldr r3, ={SRC_FILM:#x}
    ldrb r3, [r3]
    cmp r3, #0x16
    movhi r3, #0x17
    push {{r2}}
    ldr r2, ={COLT:#x}
    ldrb r3, [r2, r3]
    pop {{r2}}
    cmp r3, #0
    ldrbeq r0, [r4, r0]
    bxeq lr
    ldr r2, ={COLOUR["vbase"]:#x}
    subs r1, r0, r2
    blo search
    ldr r2, ={len(vblob)}
    cmp r1, r2
    ldrlo r2, ={VBLOB:#x}
    ldrblo r0, [r2, r1]
    bxlo lr
search:
    push {{r4, r5}}
    ldr r1, ={OKEYS:#x}
    mov r2, #0
    ldr ip, ={len(OVR)}
loop:
    cmp r2, ip
    bhs miss
    add r5, r2, ip
    lsr r5, r5, #1
    ldr r4, [r1, r5, lsl #2]
    cmp r4, r0
    addlo r2, r5, #1
    movhi ip, r5
    bne loop
    ldr r1, ={OVALS:#x}
    mov r2, #{NCOL}
    mla r1, r5, r2, r1
    sub r3, r3, #1
    ldrb r0, [r1, r3]
    pop {{r4, r5}}
    bx lr
miss:
    pop {{r4, r5}}
    ldrb r0, [r4, r0]
    bx lr
""")
assert len(h2) <= 0x1C0
put(H2, h2, "hook2: cfg byte getter, NN/RA values from X-S20 under the flag")

# ---------------------------------------------------------------- tone curves
# 0x11c2b84(id r0, type r1, out r2) copies the 0x50-byte body of curve record (type, id).
# Under the flag, records listed from the X-S20 (new ids, or ids whose body differs) win.
CURVE_FN = 0x11C2B84
assert (
    u32(CURVE_FN) == 0xE92D4830 and u32(CURVE_FN + 4) == 0xE28DB00C
)  # push {r4,r5,fp,lr}; add fp,sp,#0xc
ckeys = COLOUR["curve_keys"]
CKEYS = place(
    b"".join(struct.pack("<I", t << 16 | i) for t, i in ckeys),
    "NN/RA curve keys (type<<16|id)",
)
CIDX = place(bytes(COLOUR["curve_body_index"]), "NN/RA curve key -> body index")
# The bodies (10 KB) live in the s00 data cave like the rest of the colour data. The s02
# zero run used before is .data (descriptors point into it) and is overwritten at runtime;
# the s00 slot is met by fujimod_firmware::encode (an optimal parse).
cbody = built(COLOUR["curves"])
CBODY = place(cbody, "NN/RA curve bodies (X-S20 3.30)")
HC = CODE_CAVE + 0x600
hc = assemble(f"""
    push {{r4, r5, fp, lr}}
    ldr r3, ={SRC_FILM:#x}
    ldrb r3, [r3]
    cmp r3, #0x16
    movhi r3, #0x17
    push {{r2}}
    ldr r2, ={CURT:#x}
    ldrb r3, [r2, r3]
    pop {{r2}}
    cmp r3, #0
    beq orig
    cmp r2, #0
    beq orig
    ldr r3, ={CKEYS:#x}
    ldr ip, ={len(ckeys)}
    mov r4, #0
    orr r5, r0, r1, lsl #16
loop:
    cmp r4, ip
    bhs orig
    ldr lr, [r3, r4, lsl #2]
    cmp lr, r5
    addne r4, r4, #1
    bne loop
    ldr r3, ={CIDX:#x}
    ldrb r4, [r3, r4]
    ldr r3, ={CBODY:#x}
    mov lr, #80
    mla r3, r4, lr, r3
    mov r4, #0
copy:
    ldrh lr, [r3, r4]
    strh lr, [r2, r4]
    add r4, r4, #2
    cmp r4, #80
    bne copy
    pop {{r4, r5, fp, pc}}
orig:
    add fp, sp, #0xc
    ldr pc, ={CURVE_FN + 8:#x}
""")
put(HC, hc, "hook: tone curve fetch, X-S20 NN/RA records under the flag")
put(CURVE_FN, struct.pack("<I", b(CURVE_FN, HC)), "curve fetch -> hook")

# ---------------------------------------------------------------- f/g id table A
# 0x11c2938 searches 0x4c-byte records (count word 0x17a344c); the X-S20 adds ids 0x1b..0x21
# (NN's f/g ids 0x1c/0x1d). Shared ids are byte-identical, so the table is extended for all films.
TA, TA_COUNT = 0x1794614, 0x17A344C
n_old = u32(TA_COUNT)
ta = place(
    bytes(X[TA : TA + 0x4C * n_old]) + built(COLOUR["table_a_new"]),
    "f/g id table A + X-S20 ids",
)
assert COLOUR["table_a_count"] * 0x4C == 0x4C * n_old + len(
    built(COLOUR["table_a_new"])
)


def movw_movt(at: int, value: int) -> bytes:
    w, t = u32(at), u32(at + 4)
    assert w & 0x0FF00000 == 0x03000000 and t & 0x0FF00000 == 0x03400000, hex(at)

    def enc(ins: int, v: int) -> int:
        return (ins & 0xFFF0F000) | ((v >> 12) & 0xF) << 16 | (v & 0xFFF)

    return struct.pack("<II", enc(w, value & 0xFFFF), enc(t, value >> 16))


for at in (0x11C2954, 0x11C2964, 0x11C29CC):
    put(at, movw_movt(at, ta), "table A base -> extended copy")
for at in (0x11C2A1C, 0x11C2B6C):
    assert u32(at) == TA + 3
    put(at, struct.pack("<I", ta + 3), "table A literal -> extended copy")
put(TA_COUNT, struct.pack("<I", COLOUR["table_a_count"]), "table A count")

# ---------------------------------------------------------------- RA-only branches
# X-S20 (struct+0x130 == RA) branches with no X-S10 counterpart, re-created on the CN path.
# 12-vector: RA always takes selector 3 (cfg 0x2255c..f all 3) of the shared table 0x2653e08.
V12 = 0x2138110
assert u32(V12) == 0xE5D5313A  # ldrb r3, [r5, #0x13a]
H12 = HC + len(hc)
H12 = (H12 + 15) & ~15
h12 = assemble(f"""
    ldr r3, ={SRC_FILM:#x}
    ldrb r3, [r3]
    cmp r3, #0x16
    movhi r3, #0x17
    push {{r2}}
    ldr r2, ={RAT:#x}
    ldrb r3, [r2, r3]
    pop {{r2}}
    cmp r3, #2
    moveq r0, #3
    ldreq pc, ={V12 + 0x18:#x}
    ldrb r3, [r5, #0x13a]
    ldr pc, ={V12 + 4:#x}
""")
put(H12, h12, "hook: RA 12-vector selector 3")
put(V12, struct.pack("<I", b(V12, H12)), "12-vector selector -> RA hook")
# 6x19 set: RA always reads cfg through its own offset table (X-S20 0x3398378), selector
# from the shared ROM table (X 0x2653dec == X-S20 0x3397578).
V6 = 0x2138420
assert u32(V6) == 0xE3540000  # cmp r4, #0
RA6 = place(
    b"".join(struct.pack("<I", v) for v in COLOUR["ra_6x19"]),
    "RA 6x19 offsets (virtual)",
)
H6 = (H12 + len(h12) + 15) & ~15
h6 = assemble(f"""
    ldr r3, ={SRC_FILM:#x}
    ldrb r3, [r3]
    cmp r3, #0x16
    movhi r3, #0x17
    push {{r2}}
    ldr r2, ={RAT:#x}
    ldrb r3, [r2, r3]
    pop {{r2}}
    cmp r3, #2
    bne normal
    ldr r3, ={RA6:#x}
    ldr pc, =0x21385e8
normal:
    cmp r4, #0
    ldrne pc, =0x21385e0
    ldr pc, =0x2138428
""")
put(H6, h6, "hook: RA 6x19 set")
put(V6, struct.pack("<I", b(V6, H6)), "6x19 set -> RA hook")
# 6 x u16 (X-S20 0x2e96648): RA reads its own offsets (0x3397780) for every selector.
V22 = 0x2138698
assert u32(V22) == 0xE5903054  # ldr r3, [r0, #0x54]
RA22 = place(
    b"".join(struct.pack("<I", v) for v in COLOUR["ra_22962"]),
    "RA 6 x u16 offsets (virtual)",
)
H22 = (H6 + len(h6) + 15) & ~15
h22 = assemble(f"""
    ldr r3, ={SRC_FILM:#x}
    ldrb r3, [r3]
    cmp r3, #0x16
    movhi r3, #0x17
    push {{r2}}
    ldr r2, ={RAT:#x}
    ldrb r3, [r2, r3]
    pop {{r2}}
    cmp r3, #2
    bne normal
    push {{r4, r5, r6, r7, fp, lr}}
    add fp, sp, #0x14
    ldrb r3, [r0, #0x55]
    ldrb r2, [r0, #0x56]
    cmp r2, #0
    movne r2, #2
    cmp r3, #0
    addne r2, r2, #1
    ldr r3, ={RA22:#x}
    mov r5, #0x18
    mla r5, r2, r5, r3
    ldr pc, =0x21386e0
normal:
    ldr r3, [r0, #0x54]
    ldr pc, ={V22 + 4:#x}
""")
put(H22, h22, "hook: RA 6 x u16 set")
put(V22, struct.pack("<I", b(V22, H22)), "6 x u16 set -> RA hook")
# Flag of X-S20 0x2e96b1c (X-S10 analog ends at 0x21389cc): for RA it is cfg 0x2255b of the
# X-S20 when struct+0x12c (X-S10 +0x59) is set, else 0; the 2b8 == 7 (X-S10 +0x148) veto stays.
V2B = 0x2138998
assert u32(V2B) == 0xE5D43059  # ldrb r3, [r4, #0x59]
H2B = (H22 + len(h22) + 15) & ~15
h2b = assemble(f"""
    ldr r3, ={SRC_FILM:#x}
    ldrb r3, [r3]
    cmp r3, #0x16
    movhi r3, #0x17
    push {{r2}}
    ldr r2, ={RAT:#x}
    ldrb r3, [r2, r3]
    pop {{r2}}
    cmp r3, #2
    bne normal
    ldrb r3, [r4, #0x59]
    cmp r3, #0
    movne r0, #{COLOUR["ra_2255b"]}
    moveq r0, #0
    ldr pc, =0x21389cc
normal:
    ldrb r3, [r4, #0x59]
    ldr pc, ={V2B + 4:#x}
""")
put(H2B, h2b, "hook: RA flag (X-S20 cfg 0x2255b)")
put(V2B, struct.pack("<I", b(V2B, H2B)), "flag function -> RA hook")
assert H2B + len(h2b) <= CODE_CAVE + 0xC4C

put(SWITCH, struct.pack("<I", b(SWITCH, H1)), "film switch entry -> hook1")
put(
    GETTER_LDRB, struct.pack("<I", b(GETTER_LDRB, H2, True)), "cfg byte getter -> hook2"
)

# ---------------------------------------------------------------- settings sync
# The settings sync 0x12cef5c stores validate(source film) into the settings record (+0xa3);
# everything downstream (live view, capture, EXIF, tables indexed by the imaging enum) reads
# that record. The validator 0x12cad14 passes only 0..0x14 and 0xff and turns NN/RA into 0
# (Provia). Letting 0x15/0x16 through overruns 21-entry enum tables (black frames on the
# camera), so the one call site hands NN/RA over as CN; hooks read the selection from SRC_FILM.
VAL, VAL_CALL = 0x12CAD14, 0x12CEF6C
assert u32(VAL_CALL) == b(VAL_CALL, VAL, link=True)
HV = CODE_CAVE + 0xB80
assert X[HV : HV + 0x40] == b"\0" * 0x40
hv = assemble(f"""
    cmp r0, #0x16
    bhi out
    push {{r2}}
    ldr r2, ={COLT:#x}
    ldrb r2, [r2, r0]
    cmp r2, #0
    movne r0, #{CN_ENUM}
    pop {{r2}}
out:
    ldr pc, ={VAL:#x}
""")
put(HV, hv, "settings sync: NN/RA -> CN")
put(
    VAL_CALL,
    struct.pack("<I", b(VAL_CALL, HV, link=True)),
    "settings sync film validate -> NN/RA hook",
)

# ---------------------------------------------------------------- menu title banner
# The film menu draws its coloured title banner (ICO_MENU_FILMNAMEBG_*) from 0x54-byte UI
# parts (icon id at +4, position halfwords at +0x14/+0x16) through a long compiled if-chain in
# 0x3a85xxx..0x3a87xxx that compares the film value case by case and ends at 0x3a85cf8 when
# nothing matches. The value is [fp-0x34] (u64) when byte 0x774 of 0x1c20640 is 0, else
# 0x3c9eea0(0x446, [fp-0x100], 1, 0). r8:sb == 0 picks the _C2 part, otherwise _C4 (CN: parts
# 0x3db2cbc / 0x3db2d10). The hook runs before the chain: NN/RA draw their own part copies.
CHAIN, CHAIN_DONE, DRAW_PART, GET_VALUE = 0x3A85B80, 0x3A85CF8, 0x38EA160, 0x3C9EEA0
MODE_BASE, CN_PART_C2 = 0x1C20640, 0x3DB2CBC
assert u32(CHAIN) == 0xE1983009 and u32(CHAIN + 4) == 0x1A000008  # orrs r3, r8, sb; bne
assert (
    u32(0x3A86390) == MODE_BASE
    and u32(CN_PART_C2 + 4) == 0xFF000142
    and u32(CN_PART_C2 + 0x58) == 0xFF000143
)
parts = alloc(4 * 0x54)
blob = b""
for film in ("NN", "RA"):
    for k, role in enumerate(("banner_c2", "banner_c4")):
        part = bytearray(X[CN_PART_C2 + 0x54 * k : CN_PART_C2 + 0x54 * (k + 1)])
        struct.pack_into("<I", part, 4, 0xFF000000 | ICONS["new"][film][role])
        blob += part
put(parts, blob, "NN/RA banner parts (copies of CN C2/C4 with new icon ids)")
HB = CODE_CAVE + 0x200
assert X[HB : HB + 0x100] == b"\0" * 0x100
# The firmware code is out of B/BL range (+-32 MiB) of the cave: far targets go through
# literals (ldr pc / ldr ip + blx ip). The chain entry becomes "ldr pc, [pc, #-4]; .word HB",
# replacing "orrs r3, r8, sb; bne 0x3a85bac" (nothing branches to CHAIN + 4).
CHAIN_NE = 0x3A85BAC
code, labels, fix, lits = [], {}, [], []


def lit(rd: int, value: int) -> None:  # ldr rd, =value
    lits.append((len(code), rd, value))
    code.append(0)


def br(cond: int, label: str) -> None:
    fix.append((len(code), cond, label))
    code.append(0)


code += [0xE92D0007]  # push {r0-r2}
lit(3, MODE_BASE)
code += [
    0xE5D32774,  # ldrb r2, [r3, #0x774]
    0xE3520000,
]  # cmp r2, #0
br(0x1, "m1")
code += [
    0xE51B0034,
    0xE51B1030,  # ldr r0, [fp, #-0x34]; ldr r1, [fp, #-0x30]
    0xE3510000,
]  # cmp r1, #0
br(0x1, "fall")
br(0xE, "check")
labels["m1"] = len(code)
code += [0xE3520001]  # cmp r2, #1
br(0x1, "fall")
code += [
    0xE51B1100,
    0xE3A02001,
    0xE3A03000,
    0xE3000446,
]  # ldr r1,[fp,#-0x100]; mov r2,#1; mov r3,#0; movw r0,#0x446
lit(12, GET_VALUE)
code += [0xE12FFF3C]  # blx ip
labels["check"] = len(code)
code += [
    0xE3500000 | NN_VALUE,  # cmp r0, #NN
    0x03A02000,
]  # moveq r2, #0
br(0x0, "draw")
code += [0xE3500000 | RA_VALUE]  # cmp r0, #RA
br(0x1, "fall")
code += [0xE3A02002]  # mov r2, #2
labels["draw"] = len(code)
code += [
    0xE28DD00C,  # add sp, sp, #12 (drop saved r0-r2)
    0xE1983009,  # orrs r3, r8, sb
    0x12822001,
]  # addne r2, r2, #1 (C4)
lit(0, parts)
code += [
    0xE3A01054,  # mov r1, #0x54
    0xE0200291,  # mla r0, r1, r2, r0
    0xE1C041B4,  # strh r4, [r0, #0x14]
    0xE1C051B6,
]  # strh r5, [r0, #0x16]
lit(12, DRAW_PART)
code += [0xE12FFF3C]  # blx ip
lit(15, CHAIN_DONE)  # ldr pc, =CHAIN_DONE
labels["fall"] = len(code)
code += [
    0xE8BD0007,  # pop {r0-r2}
    0xE1983009,
]  # orrs r3, r8, sb (replaced)
code += [0x159FF000 | 0]  # ldrne pc, =CHAIN_NE (offset patched)
ne_ix = len(code) - 1
lit(15, CHAIN + 8)  # ldr pc, =CHAIN + 8
pool = len(code)
values = []
for _i, _rd, v in lits:
    if v not in values:
        values.append(v)
values.append(CHAIN_NE)
code += values
for i, rd, v in lits:
    code[i] = ldr_lit(rd, HB + 4 * i, HB + 4 * (pool + values.index(v)))
code[ne_ix] = (
    ldr_lit(15, HB + 4 * ne_ix, HB + 4 * (pool + values.index(CHAIN_NE))) & 0x0FFFFFFF
) | 0x10000000
for i, cond, label in fix:
    dst = HB + 4 * labels[label]
    code[i] = (cond << 28) | 0x0A000000 | (((dst - (HB + 4 * i + 8)) >> 2) & 0xFFFFFF)
assert 4 * len(code) <= 0x100
put(
    HB,
    b"".join(struct.pack("<I", w) for w in code),
    "hook: film menu title banner for NN/RA",
)
put(
    CHAIN,
    struct.pack("<II", 0xE51FF004, HB),
    "banner if-chain -> NN/RA banner hook (ldr pc)",
)

# ---------------------------------------------------------------- shooting-screen film icon
# The live-view info screen draws the film icon (ICO_FILM_*_OL, 36x36) in 0x3b797xx: r8:sb =
# film value (0x391e6f8(0x446)); an if-chain from 0x3b798c4 picks a 0x54-byte template part per
# value, passes it to 0x3921d2c(tpl, 0x14, 0x26, 0x26, [0x4f, 0x4f, 0x4f]) and draws the
# returned part at ([fp-0x28], [fp-0x2c]); no match ends at 0x3b79c2c. In mode 1 (byte 0x774)
# the value is 0x3c9eea0(0x446, [fp-0x40], 1, 0). NN/RA get CN's template with their icon.
OSD_CHAIN, OSD_DONE, OSD_PREP, CN_OSD_TPL = 0x3B798C4, 0x3B79C2C, 0x3921D2C, 0x3E8B0D0
assert (
    u32(OSD_CHAIN) == 0xE59F3F14 and u32(OSD_CHAIN + 4) == 0xE5D32774
)  # ldr r3,=MODE_BASE; ldrb r2,[r3,#0x774]
assert (
    u32(OSD_CHAIN + 8 + 0xF14) == MODE_BASE
    and u32(CN_OSD_TPL + 4) == 0xFF000000 | ICONS["cn"]["overlay"]
)
tpls = alloc(2 * 0x54)
blob = b""
for film in ("NN", "RA"):
    t = bytearray(X[CN_OSD_TPL : CN_OSD_TPL + 0x54])
    struct.pack_into("<I", t, 4, 0xFF000000 | ICONS["new"][film]["overlay"])
    blob += t
put(
    tpls,
    blob,
    "NN/RA shooting-screen film icon templates (copies of CN with new icons)",
)
HO = CODE_CAVE + 0x300
assert X[HO : HO + 0x100] == b"\0" * 0x100
code, labels, fix, lits = [], {}, [], []
code += [0xE3590000]  # cmp sb, #0
br(0x1, "fall")
lit(3, MODE_BASE)
code += [
    0xE5D32774,  # ldrb r2, [r3, #0x774]
    0xE3520000,  # cmp r2, #0
    0x01A00008,
]  # moveq r0, r8
br(0x0, "check")
code += [0xE3520001]  # cmp r2, #1
br(0x1, "fall")
code += [
    0xE51B1040,
    0xE3A02001,
    0xE3A03000,
    0xE3000446,
]  # ldr r1,[fp,#-0x40]; mov r2,#1; mov r3,#0; movw r0,#0x446
lit(12, GET_VALUE)
code += [0xE12FFF3C]  # blx ip
labels["check"] = len(code)
lit(1, tpls)
code += [0xE3500000 | NN_VALUE]  # cmp r0, #NN
br(0x0, "draw")
code += [
    0xE3500000 | RA_VALUE,  # cmp r0, #RA
    0x02811054,
]  # addeq r1, r1, #0x54
br(0x1, "fall")
labels["draw"] = len(code)
code += [
    0xE1A00001,  # mov r0, r1
    0xE3A0304F,  # mov r3, #0x4f
    0xE58D3008,
    0xE58D3004,
    0xE58D3000,  # str r3, [sp, #8/#4/#0]
    0xE3A03026,
    0xE1A02003,  # mov r3, #0x26; mov r2, r3
    0xE3A01014,
]  # mov r1, #0x14
lit(12, OSD_PREP)
code += [
    0xE12FFF3C,  # blx ip
    0xE51B2028,
    0xE1C021B4,  # ldr r2, [fp, #-0x28]; strh r2, [r0, #0x14]
    0xE51B202C,
    0xE1C021B6,
]  # ldr r2, [fp, #-0x2c]; strh r2, [r0, #0x16]
lit(12, DRAW_PART)
code += [0xE12FFF3C]  # blx ip
lit(15, OSD_DONE)
labels["fall"] = len(code)
lit(3, MODE_BASE)
code += [0xE5D32774]  # ldrb r2, [r3, #0x774] (replaced pair)
lit(15, OSD_CHAIN + 8)
pool = len(code)
values = []
for _i, _rd, v in lits:
    if v not in values:
        values.append(v)
code += values
for i, rd, v in lits:
    code[i] = ldr_lit(rd, HO + 4 * i, HO + 4 * (pool + values.index(v)))
for i, cond, label in fix:
    dst = HO + 4 * labels[label]
    code[i] = (cond << 28) | 0x0A000000 | (((dst - (HO + 4 * i + 8)) >> 2) & 0xFFFFFF)
assert 4 * len(code) <= 0x100
put(
    HO,
    b"".join(struct.pack("<I", w) for w in code),
    "hook: shooting-screen film icon for NN/RA",
)
put(
    OSD_CHAIN,
    struct.pack("<II", 0xE51FF004, HO),
    "OSD film if-chain -> NN/RA hook (ldr pc)",
)

# ---------------------------------------------------------------- info-screen film icon
# The info display (DISP layout with the black settings grid) draws the FILM tile from
# ICO_INFO_FILM_* parts (CN: part 0x3d24d20, icon 0x749) in function 0x39b2800. Its if-chain
# tests the value u64 [fp-0x144] in mode 0 and 0x3c9eea0(0x446, [fp-0x358], 1, 0) in mode 1;
# the CN case 0x39bd088 ends at 0x39bbdc0. The CN tests start at two places that every
# unmatched value passes: 0x39bba30 (mode-0 flow) and 0x39bcf38 (after the mode-1 test of
# value 0x10). Both "ldr r3, =MODE_BASE; ldrb rX, [r3, #0x774]" pairs become a jump to a hook
# that draws an NN/RA part copy, or replays the pair and returns.
INFO_DONE, INFO_PREP2, CN_INFO_PART = 0x39BBDC0, 0x38E7ABC, 0x3D24D20
assert u32(CN_INFO_PART + 4) == 0xFF000000 | ICONS["cn_info"]["info"]
assert u32(0x39BD0A0) == 0xE59F0C34 and u32(0x39BD0A0 + 8 + 0xC34) == CN_INFO_PART
infos = alloc(2 * 0x54)
blob = b""
for film in ("NN", "RA"):
    t = bytearray(X[CN_INFO_PART : CN_INFO_PART + 0x54])
    struct.pack_into("<I", t, 4, 0xFF000000 | ICONS["new"][film]["info"])
    blob += t
put(infos, blob, "NN/RA info-screen film parts (copies of CN with new icons)")


def info_hook(at: int, site: int, ldrb: int) -> None:
    assert X[at : at + 0x100] == b"\0" * 0x100
    assert u32(site) & 0xFFFFF000 == 0xE51F3000 or u32(site) & 0xFFFFF000 == 0xE59F3000
    off = u32(site) & 0xFFF
    lit_at = site + 8 + (off if u32(site) & (1 << 23) else -off)
    assert u32(lit_at) == MODE_BASE and u32(site + 4) == ldrb, hex(site)
    code, labels, fix, lits = [], {}, [], []

    def lit(rd: int, value: int) -> None:
        lits.append((len(code), rd, value))
        code.append(0)

    def br(cond: int, label: str) -> None:
        fix.append((len(code), cond, label))
        code.append(0)

    lit(3, MODE_BASE)
    code += [
        0xE5D32774,  # ldrb r2, [r3, #0x774]
        0xE3520000,
    ]  # cmp r2, #0
    br(0x1, "m1")
    code += [
        0xE24B1F51,  # sub r1, fp, #0x144
        0xE5910000,
        0xE5911004,  # ldr r0, [r1]; ldr r1, [r1, #4]
        0xE3510000,
    ]  # cmp r1, #0
    br(0x1, "fall")
    br(0xE, "check")
    labels["m1"] = len(code)
    code += [0xE3520001]  # cmp r2, #1
    br(0x1, "fall")
    code += [
        0xE51B1358,
        0xE3A02001,
        0xE3A03000,
        0xE3000446,
    ]  # ldr r1,[fp,#-0x358]; mov r2,#1; mov r3,#0; movw r0,#0x446
    lit(12, GET_VALUE)
    code += [0xE12FFF3C]  # blx ip
    labels["check"] = len(code)
    lit(1, infos)
    code += [0xE3500000 | NN_VALUE]  # cmp r0, #NN
    br(0x0, "draw")
    code += [
        0xE3500000 | RA_VALUE,  # cmp r0, #RA
        0x02811054,
    ]  # addeq r1, r1, #0x54
    br(0x1, "fall")
    labels["draw"] = len(code)
    code += [
        0xE1A00001,  # mov r0, r1
        0xE3A0304F,  # mov r3, #0x4f
        0xE58D3008,
        0xE58D3004,
        0xE58D3000,  # str r3, [sp, #8/#4/#0]
        0xE3A02026,  # mov r2, #0x26
        0xE3A01018,
    ]  # mov r1, #0x18
    lit(12, OSD_PREP)
    code += [
        0xE12FFF3C,  # blx ip
        0xE1A04000,
    ]  # mov r4, r0
    lit(12, INFO_PREP2)
    code += [
        0xE12FFF3C,  # blx ip
        0xE280007D,  # add r0, r0, #0x7d
        0xE1C401B0,  # strh r0, [r4, #0x10]
        0xE1A00004,
    ]  # mov r0, r4
    lit(12, DRAW_PART)
    code += [0xE12FFF3C]  # blx ip
    lit(15, INFO_DONE)
    labels["fall"] = len(code)
    lit(3, MODE_BASE)
    code += [ldrb]  # replayed ldrb
    lit(15, site + 8)
    pool = len(code)
    values = []
    for _i, _rd, v in lits:
        if v not in values:
            values.append(v)
    code += values
    for i, rd, v in lits:
        code[i] = ldr_lit(rd, at + 4 * i, at + 4 * (pool + values.index(v)))
    for i, cond, label in fix:
        dst = at + 4 * labels[label]
        code[i] = (
            (cond << 28) | 0x0A000000 | (((dst - (at + 4 * i + 8)) >> 2) & 0xFFFFFF)
        )
    assert 4 * len(code) <= 0x100
    put(
        at,
        b"".join(struct.pack("<I", w) for w in code),
        f"hook: info-screen film icon for NN/RA ({site:#x})",
    )
    put(
        site,
        struct.pack("<II", 0xE51FF004, at),
        "info film if-chain CN test -> NN/RA hook (ldr pc)",
    )


assert u32(OSD_PREP) == u32(0x3921D2C)
info_hook(CODE_CAVE + 0x400, 0x39BBA30, 0xE5D33774)  # ldrb r3, [r3, #0x774]
info_hook(CODE_CAVE + 0x500, 0x39BCF38, 0xE5D32774)  # ldrb r2, [r3, #0x774]

# ---------------------------------------------------------------- colour records (cfg)
cfg_edits = []

out = {
    "emu_edits": edits,
    "cfg_edits": cfg_edits,
    "src_film": SRC_FILM,
    "cave_used": [DATA_CAVE, cave],
}
(BUILD / ("xs10-patch-diag.json" if DIAG else "xs10-patch.json")).write_text(
    json.dumps(out, indent=1)
)
assert cave <= CAVE_END, hex(cave)
print(
    len(edits), "code edits,", len(cfg_edits), "cfg edits; data cave used to", hex(cave)
)
