"""Publication checks use synthetic files, never firmware or real credentials."""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "publication_audit", Path(__file__).with_name("audit-public.py")
)
assert spec is not None and spec.loader is not None
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class PublicationAuditTests(unittest.TestCase):
    def test_this_directory_passes(self) -> None:
        self.assertIn("README.md", audit.inspect())

    def check(self, name: str, content: bytes, reason: str) -> None:
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(audit, "HERE", Path(folder)),
        ):
            (Path(folder) / name).write_bytes(content)
            with self.assertRaisesRegex(ValueError, reason):
                audit.inspect()

    def test_derived_files_rejected(self) -> None:
        self.check("xs10-code.bin", b"\0" * 4, "unexpected file type")
        self.check("xs10-patch.json", b"{}", "unexpected file type")

    def test_hex_blob_and_personal_path_rejected(self) -> None:
        self.check("notes.md", b"a1" * 200, "hexadecimal blob")
        private = "/".join(["", "Users", "example-user", "FWUP0025.DAT"])
        self.check("notes.md", private.encode(), "personal directory")

    def test_build_directory_skipped(self) -> None:
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(audit, "HERE", Path(folder)),
        ):
            (Path(folder) / "build").mkdir()
            (Path(folder) / "build" / "xs10-code.bin").write_bytes(b"\0")
            (Path(folder) / "README.md").write_text("ok")
            self.assertEqual(audit.inspect(), ["README.md"])


if __name__ == "__main__":
    unittest.main()
