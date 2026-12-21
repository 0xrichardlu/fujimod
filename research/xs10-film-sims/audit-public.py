#!/usr/bin/env python3
"""Check that this directory holds only reviewed source text: no firmware-derived data.

The build directory (ignored by Git) is skipped: it holds what prepare.py and the
generators derive from the reader's own update files, which are never published.
"""

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ALLOWED = {".py", ".md"}
NAMES = {".gitignore"}
PATTERNS = {
    "absolute personal directory": r"""(?:^|[\s"'=(])/(?:home|Users|Volumes)/[^\s"')]+""",
    "Windows personal directory": r"[A-Za-z]:\\(?:Users|Documents and Settings)\\",
    "private key": r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})",
    "long hexadecimal blob": r"[0-9a-fA-F]{257,}",
}


def source_files() -> list[Path]:
    return sorted(
        path
        for path in HERE.rglob("*")
        if path.is_file()
        and not {"__pycache__", "build"} & set(path.relative_to(HERE).parts)
    )


def inspect() -> list[str]:
    names: list[str] = []
    failures: list[tuple[str, str]] = []
    for path in source_files():
        name = path.relative_to(HERE).as_posix()
        raw = path.read_bytes()
        if path.suffix not in ALLOWED and path.name not in NAMES:
            failures.append((name, "unexpected file type (binary or derived data)"))
            continue
        if b"\0" in raw or len(raw) > 262144:
            failures.append((name, "binary data or oversized file"))
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            failures.append((name, "not UTF-8 source text"))
            continue
        failures += [
            (name, description)
            for description, pattern in PATTERNS.items()
            if re.search(pattern, text, re.M)
        ]
        names.append(name)
    if failures:
        raise ValueError("\n".join(f"{name}: {reason}" for name, reason in failures))
    return names


def main() -> None:
    names = inspect()
    print(f"PASS publication audit: {len(names)} source files, no derived data")


if __name__ == "__main__":
    main()
