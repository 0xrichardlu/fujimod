"""Shared inputs: the two official updates the reader supplies, and the build directory.

Nothing derived from Fujifilm firmware is kept in this directory. prepare.py checks both
updates by SHA-256 and writes every intermediate the generators read into the build
directory (default: build/ next to this file, ignored by Git).
"""

import argparse
import json
import struct
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent

XS10_SHA256 = (
    "141e8c3882dd456d3b954fd1dd3681b86e7d001f617dca2fb8d8dfd4f7eede53"  # X-S10 3.11
)
XS20_SHA256 = (
    "ca1c02452f8eb7763a5a4d2b042665dd10156d63dfa63b8da316e0385889ea8b"  # X-S20 3.30
)

# Decoded-DAT offset of the configuration block (cfgdata) in both updates.
CFG_OFFSET, CFG_SIZE = 0xC0274, 0x30000


@dataclass(frozen=True)
class Stream:
    name: str
    offset: int  # decoded-DAT offset of the method-4 stream
    base: int | None  # RAM address of its first decoded byte, when it is loaded whole


XS10_STREAMS = (
    Stream("s00", 0x260274, 0x1021000),
    Stream("s01", 0x620274, 0x1EAF000),
    Stream("s02", 0xB40274, 0x38E7000),
    Stream("s03", 0x1800274, None),  # resources, decoded at 0x1e0000 by the camera
)
XS20_STREAMS = (
    Stream("s00", 0x300274, None),
    Stream("s01", 0x840274, None),
    Stream("s03", 0x24A0274, None),
)
# The X-S10 code image spans every loaded stream.
CODE_IMAGE_SIZE = 0x4280000


def build_dir(argv: list[str] | None = None) -> Path:
    """The build directory named by --build, or build/ next to this file."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--build", type=Path, default=HERE / "build")
    known, _ = parser.parse_known_args(argv)
    return Path(known.build)


def method4(stream: bytes) -> bytes:
    """Decode one method-4 stream: a 20-byte header, then literal runs and back references."""
    unpacked, packed, _, page, method = struct.unpack_from("<5I", stream)
    if (page, method) != (0x4000, 4):
        raise ValueError("not a method-4 stream")
    out = bytearray()
    at = 20
    while at < packed:
        token = stream[at]
        if token < 0x80:
            out += stream[at + 1 : at + 1 + token]
            at += 1 + token
            continue
        second = stream[at + 1]
        distance = ((token & 0x7F) << 4) | (second >> 4)
        for _ in range(second & 15):
            out.append(out[-distance])
        at += 2
    if len(out) != unpacked:
        raise ValueError(f"decoded {len(out)} bytes, header says {unpacked}")
    return bytes(out)


def read(build: Path, name: str) -> bytes:
    return (build / name).read_bytes()


def update_path(build: Path, camera: str) -> Path:
    """The path of an update file prepare.py checked (camera: "xs10" or "xs20")."""
    return Path(json.loads((build / "inputs.json").read_text())[camera])
