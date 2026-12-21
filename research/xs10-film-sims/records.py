"""Film-record data for porting NN/RA from X-S20 3.30 cfgdata into X-S10 3.11 cfgdata.
cfg offsets are relative to the configuration block (decoded DAT offset 0xc0000)."""

import json
from typing import Any

from inputs import build_dir, read

BUILD = build_dir()
X, Z = read(BUILD, "cfg-xs10.bin"), read(BUILD, "cfg-xs20.bin")
# (name, X table base, Z table base, stride, record index of first record)
T = [
    ("matrix", 0xA07E, 0xA9FE, 18),
    ("8B", 0xA428, 0xAEA8, 8),
    ("48B", 0xA4E0, 0xB090, 48),
    ("24B", 0xAF38, 0xBCB8, 24),
]
# 48B table: map value v selects record v-1 at 0xa510 (X) / 0xb0c0 (Z); base given for v=0
new = {
    "NN": {"matrix": 0x13, "8B": 0x0A, "48B": 0x08, "24B": 0x0C},
    "RA": {"matrix": 0x15, "8B": 0x10, "48B": 0x00, "24B": 0x0E},
}
filler_ok = True
writes: list[dict[str, Any]] = []
for name, xb, zb, st in T:
    # check existing records identical up to the X-S10 record count used
    for film, recs in new.items():
        r = recs[name]
        if name == "48B" and r == 0:
            continue
        zrec = Z[zb + r * st : zb + (r + 1) * st]
        xrec = X[xb + r * st : xb + (r + 1) * st]
        if name == "8B" and r == 0x10:
            assert zrec == xrec
            continue
        writes.append({
            "film": film,
            "table": name,
            "cfg_offset": xb + r * st,
            "old": xrec.hex(),
            "new": zrec.hex(),
        })
# verify shared records 1..7 identical between X and Z in each table
for name, xb, zb, st in T:
    n = 7
    same = all(
        X[xb + r * st : xb + (r + 1) * st] == Z[zb + r * st : zb + (r + 1) * st]
        for r in range(1, n + 1)
    )
    print(name, "records 1..7 identical:", same)
(BUILD / "record-writes.json").write_text(json.dumps(writes, indent=1))
for w in writes:
    print(
        w["film"], w["table"], hex(w["cfg_offset"]), w["old"][:24], "->", w["new"][:24]
    )
