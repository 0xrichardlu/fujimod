"""Give NN/RA their own icons on the X-S10 3.11 .

The UI icons live in the s03 resource stream (decoded at RAM 0x1e0000): an entry table at
s03 offset 0x9240, entry for icon id k = {u32 height<<16|width, u32 type, u32 RAM pointer}
at 0x9240 + 12*k, each pointing to an OpenVG-style "GVFF" vector graphic.

The stream keeps its size (recompress needs the same decoded length and RAM layout stays
as stock): the X-S20 3.30 donor graphics overwrite the graphics of optical-viewfinder lens
frame icons (OVF14LENS, 0xd12..0xd4e), which no X-S10 code or data references and which an
X-S10 cannot show (no optical viewfinder). Ten of those ids are reused for NN/RA; the other
ids whose graphics are overwritten are pointed at an intact OVF graphic.

X-S20 3.30 donor ids are from its own film menu records (u64 fields, same order as the
X-S10's 0x30-byte records): [1] value icon, [4] film icon, [6] overlay icon, [8] menu
image; its quick-menu film icons follow the menu order. X-S20 table: 16-byte entries
{u32 dims, u32 type, u64 pointer (base 0x580000)}.

usage: python xs10_icons.py [--build DIR]  ->  s03-nnra.bin, xs10-icons.json
"""

import json
import struct

from inputs import build_dir, read

BUILD = build_dir()
XS = bytearray(read(BUILD, "xs10-s03.bin"))
X20 = read(BUILD, "xs20-s03.bin")
RAM = 0x1E0000
TABLE, COUNT = 0x9240, 3944


def entry(k: int) -> tuple[int, int, int]:
    dims, kind, ptr = struct.unpack_from("<3I", XS, TABLE + 12 * k)
    return int(dims), int(kind), int(ptr)


def set_entry(k: int, dims: int, kind: int, ptr: int) -> None:
    struct.pack_into("<3I", XS, TABLE + 12 * k, dims, kind, ptr)


# Self-checks of the layout: Classic Neg menu image and quick-menu icon.
assert entry(0x83B)[0] == 160 << 16 | 160 and entry(0x910)[0] == 48 << 16 | 80
assert XS[entry(0x83B)[2] - RAM :][:4] == b"GVFF"

# X-S20 table: first entry is {0x1e000e, 1, ptr}; its id k sits at index k - 1.
X20_BASE = 0x580000
s20 = next(
    i
    for i in range(0, 0x40000, 4)
    if struct.unpack_from("<IIQ", X20, i)[:2] == (0x1E000E, 1)
)


def donor(k: int) -> tuple[int, int, bytes]:
    dims, kind, ptr = struct.unpack_from("<IIQ", X20, s20 + 16 * (k - 1))
    o = ptr - X20_BASE
    assert (
        X20[o : o + 4] == b"GVFF"
        and X20[o + 8 : o + 16] == XS[entry(0x83B)[2] - RAM + 8 :][:8]
    ), hex(k)
    end = X20.find(b"GVFF", o + 4)
    return int(dims), int(kind), X20[o:end]


DONORS = {  # X-S20 3.30 ids
    "NN": {
        "value": 0xBDD,
        "film": 0x997,
        "overlay": 0x48D,
        "image": 0x998,
        "quick": 0xA7C,
    },
    "RA": {
        "value": 0xBD9,
        "film": 0x98F,
        "overlay": 0x48E,
        "image": 0x990,
        "quick": 0xA78,
    },
}
# The CN icons the copied NN/RA records carry, by role (checked against the menu records).
CN = {"value": 0xA48, "film": 0x83A, "overlay": 0x3CC, "image": 0x83B, "quick": 0x910}
for role, k in CN.items():
    assert entry(k)[0] == donor(DONORS["NN"][role])[0], role  # same display size

# Space: graphics owned only by OVF ids, contiguous.
REGIONS = [
    (0x56A920, 0x4AEC, range(0xD29, 0xD30)),
    (0x58B008, 0x3034, range(0xD32, 0xD38)),
]
ptrs = sorted({entry(k)[2] for k in range(COUNT)})
for start, size, ids in REGIONS:
    owned = {k for k in range(COUNT) if start <= entry(k)[2] < start + size}
    assert owned == set(ids), (hex(start), sorted(map(hex, owned)))
    assert start + size in ptrs  # the next graphic starts right after
spare = list(range(0xD29, 0xD30)) + list(range(0xD32, 0xD38)) + [0xD38, 0xD39, 0xD3A]
INTACT = entry(0xD12)[2]  # OVF graphic outside both regions

blobs = sorted(
    ((f, role, *donor(k)) for f, roles in DONORS.items() for role, k in roles.items()),
    key=lambda b: -len(b[4]),
)
# Menu title banners (ICO_MENU_FILMNAMEBG_*_C2/_C4, 350x68), placed after the record icons so
# those keep their ids. X-S20 0x159..0x176 match the X-S10 0x12c..0x145 graphics one to one
# up to CN (0x16f/0x170 = X-S10 0x142/0x143); NN is 0x172/0x174, RA 0x175/0x176.
BANNERS = {
    "NN": {"banner_c2": 0x172, "banner_c4": 0x174},
    "RA": {"banner_c2": 0x175, "banner_c4": 0x176},
}
CN_BANNERS = {"banner_c2": 0x142, "banner_c4": 0x143}
for film, roles in BANNERS.items():
    for role, k in roles.items():
        assert entry(CN_BANNERS[role])[0] == donor(k)[0], (film, role)
        blobs.append((film, role, *donor(k)))
# Info-screen film icons (ICO_INFO_FILM_*, 60x30): X-S20 0x86c is byte-identical to the
# X-S10 CN icon 0x749 (the one the info screen draws for CN); NN 0x86e, RA 0x86f follow
# after ETERNA BLEACH BYPASS 0x86d.
INFO = {"NN": {"info": 0x86E}, "RA": {"info": 0x86F}}
CN_INFO = {"info": 0x749}
for film, roles in INFO.items():
    for role, k in roles.items():
        assert entry(CN_INFO[role])[0] == donor(k)[0], (film, role)
        blobs.append((film, role, *donor(k)))
DONORS = {f: {**DONORS[f], **BANNERS[f], **INFO[f]} for f in DONORS}
cursor = [start for start, _, _ in REGIONS]
ends = [start + size for start, size, _ in REGIONS]
new_ids = {"NN": {}, "RA": {}}
for film, role, dims, kind, data in blobs:
    r = next(i for i in range(len(REGIONS)) if cursor[i] + len(data) <= ends[i])
    at = cursor[r]
    cursor[r] = (at + len(data) + 3) & ~3
    o = at - RAM
    XS[o : o + len(data)] = data
    k = spare.pop(0)
    set_entry(k, dims, kind, at)
    new_ids[film][role] = k
    print(
        f"{film} {role:7} X-S20 {DONORS[film][role]:#x} -> id {k:#x} at {at:#x} ({len(data):#x} bytes)"
    )
for k in spare:
    dims, kind, _ = entry(k)
    set_entry(k, dims, kind, INTACT)
    print(f"spare id {k:#x} -> intact OVF graphic {INTACT:#x}")
for i, (start, size, _) in enumerate(REGIONS):
    print(f"region {start:#x}: used {cursor[i] - start:#x} of {size:#x}")

(BUILD / "s03-nnra.bin").write_bytes(XS)
(BUILD / "xs10-icons.json").write_text(
    json.dumps(
        {
            "cn": CN,
            "cn_banners": CN_BANNERS,
            "cn_info": CN_INFO,
            "new": new_ids,
            "stream_dat_offset": 0x1800274,
        },
        indent=1,
    )
)
print("wrote s03-nnra.bin, xs10-icons.json")
