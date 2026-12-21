"""Assemble position-independent ARM (A32) snippets with clang; returns the .text bytes.

Hooks use only local labels and literal loads (ldr rX, =ABS / ldr pc, =ABS), so the bytes
can be placed anywhere."""

import os
import struct
import subprocess
import tempfile
from pathlib import Path


def assemble(src: str) -> bytes:
    with tempfile.TemporaryDirectory() as d:
        s, o = os.path.join(d, "h.s"), os.path.join(d, "h.o")
        Path(s).write_text(".syntax unified\n.arm\n.text\n" + src + "\n.ltorg\n")
        subprocess.run(
            ["clang", "--target=armv7a-none-eabi", "-c", s, "-o", o], check=True
        )
        e = Path(o).read_bytes()
    (shoff,) = struct.unpack_from("<I", e, 0x20)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", e, 0x2E)
    secs = [struct.unpack_from("<10I", e, shoff + i * shentsize) for i in range(shnum)]
    strtab = secs[shstrndx]

    def name(off: int) -> str:
        return e[strtab[4] + off : e.index(b"\0", strtab[4] + off)].decode()

    for sh in secs:
        if name(sh[0]) == ".rel.text" and sh[5]:
            raise SystemExit(
                "snippet needs relocations: use literal loads for absolute targets"
            )
    for sh in secs:
        if name(sh[0]) == ".text":
            return e[sh[4] : sh[4] + sh[5]]
    raise SystemExit("no .text")
