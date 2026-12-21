"""Write NN/RA names and short descriptions into every X-S10 3.11 message bank.

The 35 language banks sit
uncompressed in FWUP0025.DAT at flash 0x1e80000 + k*0x40000; each loads at RAM
0x8a0000. A bank starts with the message table: 8-byte entries {u32 header =
lines<<16 | layout, u32 RAM address of the line records}; a line record is
{u32 RAM address of a UTF-16LE string, u32, u32}. IDs 0x399..0x39c (slot-1/2
messages; the X-S10 has one card slot) are repointed at new text appended to
each bank's free tail. Output: xs10-names.json in the build directory (raw_edits on the
decoded DAT, plus RAM pokes of bank 0 for the emulator).
"""

import json
import struct

from inputs import build_dir, update_path

BUILD = build_dir()
DAT = update_path(BUILD, "xs10")
inv = bytes(b ^ 0xFF for b in DAT.read_bytes())

HDR, BANK0, BANK_SIZE, BANKS, RAM = 0x274, 0x1E80000, 0x40000, 35, 0x8A0000
NN_NAME, NN_DESC, RA_NAME, RA_DESC = 0x399, 0x39A, 0x39B, 0x39C
CN_NAME, CN_DESC = 0xBAE, 0xB73
OLD = {0x399: 0x10244, 0x39A: 0x10244, 0x39B: 0x20208, 0x39C: 0x20208}

TEXT_JA = {
    NN_NAME: ["ノスタルジックネガ"],
    NN_DESC: [
        "琥珀調のハイライトと",
        "豊かなシャドウトーンで",
        "懐かしい雰囲気に仕上げます",
    ],
    RA_NAME: ["REALA ACE"],
    RA_DESC: ["忠実な発色と", "メリハリのある階調で", "幅広い被写体に適します"],
}
TEXT_EN = {
    NN_NAME: ["NOSTALGIC Neg."],
    NN_DESC: ["Amber-tinted highlights and rich", "shadow tones for a nostalgic look"],
    RA_NAME: ["REALA ACE"],
    RA_DESC: ["True-to-life color with crisp", "tonality for any subject"],
}
REF = {NN_NAME: CN_NAME, RA_NAME: CN_NAME, NN_DESC: CN_DESC, RA_DESC: CN_DESC}

raw_edits, pokes = [], []
for k in range(BANKS):
    base = HDR + BANK0 + k * BANK_SIZE
    bank = bytearray(inv[base : base + BANK_SIZE])

    def u(o: int, bank: bytearray = bank) -> int:
        return int(struct.unpack_from("<I", bank, o)[0])

    used = len(bank.rstrip(b"\xff"))  # erased-flash tail
    tail = (used + 0x20) & ~0xF
    start = tail
    text = TEXT_JA if k == 0 else TEXT_EN
    for mid, lines in text.items():
        assert u(mid * 8) == OLD[mid], (k, hex(mid), hex(u(mid * 8)))
        ref_hdr, ref_arr = u(REF[mid] * 8), u(REF[mid] * 8 + 4)
        ref_line = bank[
            ref_arr - RAM + 4 : ref_arr - RAM + 12
        ]  # line record words 1..2
        arr = tail
        tail += 12 * len(lines)
        recs = b""
        for line in lines:
            s = line.encode("utf-16-le") + b"\0\0"
            recs += struct.pack("<I", RAM + tail) + ref_line
            bank[tail : tail + len(s)] = s
            tail = (tail + len(s) + 3) & ~3
        bank[arr : arr + len(recs)] = recs
        struct.pack_into(
            "<II", bank, mid * 8, (len(lines) << 16) | (ref_hdr & 0xFFFF), RAM + arr
        )
    assert tail < 0x3F000, (k, hex(tail))
    for off, end in ((NN_NAME * 8, RA_DESC * 8 + 8), (start, tail)):
        old, new = inv[base + off : base + end], bytes(bank[off:end])
        raw_edits.append({
            "offset": base + off,
            "old": old.hex(),
            "new": new.hex(),
            "reason": f"bank {k}",
        })
        if k == 0:
            for i in range(0, end - off, 4):
                w = struct.unpack_from("<I", new, i)[0]
                pokes.append({
                    "at_ms": 0,
                    "poke": {"address": RAM + off + i, "value": w},
                })

out = {"raw_edits": raw_edits, "bank0_pokes": pokes}
(BUILD / "xs10-names.json").write_text(json.dumps(out, indent=1))
print(len(raw_edits), "raw edits over", BANKS, "banks;", len(pokes), "bank-0 pokes")
