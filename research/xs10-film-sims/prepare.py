"""Check the two official updates and write the intermediates the generators read.

usage: python prepare.py --xs10 FWUP0025.DAT --xs20 FWUP0031.DAT [--build DIR]

Writes into the build directory:
  inputs.json               paths of the two checked updates
  xs10-code.bin             X-S10 s00/s01/s02 decoded at their load addresses
  xs10-s03.bin              X-S10 resources (icons)
  xs20-s00.bin, xs20-s01.bin, xs20-s03.bin   X-S20 streams as decoded
  cfg-xs10.bin, cfg-xs20.bin                configuration blocks
"""

import argparse
import hashlib
import json
from pathlib import Path

from inputs import (
    CFG_OFFSET,
    CFG_SIZE,
    CODE_IMAGE_SIZE,
    HERE,
    XS10_SHA256,
    XS10_STREAMS,
    XS20_SHA256,
    XS20_STREAMS,
    method4,
)


def checked(path: Path, expected: str) -> bytes:
    data = path.read_bytes()
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        raise SystemExit(f"{path}: SHA-256 {actual}, expected {expected}")
    return bytes(byte ^ 0xFF for byte in data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--xs10", type=Path, required=True, help="X-S10 3.11 FWUP0025.DAT"
    )
    parser.add_argument(
        "--xs20", type=Path, required=True, help="X-S20 3.30 FWUP0031.DAT"
    )
    parser.add_argument("--build", type=Path, default=HERE / "build")
    args = parser.parse_args()
    build = Path(args.build)
    build.mkdir(parents=True, exist_ok=True)

    xs10 = checked(args.xs10, XS10_SHA256)
    xs20 = checked(args.xs20, XS20_SHA256)
    code = bytearray(CODE_IMAGE_SIZE)
    for stream in XS10_STREAMS:
        decoded = method4(xs10[stream.offset :])
        if stream.base is None:
            (build / f"xs10-{stream.name}.bin").write_bytes(decoded)
        else:
            code[stream.base : stream.base + len(decoded)] = decoded
    (build / "xs10-code.bin").write_bytes(code)
    for stream in XS20_STREAMS:
        (build / f"xs20-{stream.name}.bin").write_bytes(method4(xs20[stream.offset :]))
    (build / "cfg-xs10.bin").write_bytes(xs10[CFG_OFFSET : CFG_OFFSET + CFG_SIZE])
    (build / "cfg-xs20.bin").write_bytes(xs20[CFG_OFFSET : CFG_OFFSET + CFG_SIZE])
    (build / "inputs.json").write_text(
        json.dumps(
            {"xs10": str(args.xs10.resolve()), "xs20": str(args.xs20.resolve())},
            indent=1,
        )
    )
    print(f"prepared {build}")


if __name__ == "__main__":
    main()
