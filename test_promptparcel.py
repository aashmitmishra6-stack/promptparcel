import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).with_name("promptparcel.py").resolve()


class ParcelTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "a.py").write_bytes("print('नमस्ते')\r\n".encode())

    def cli(self, *args, status=0):
        result = subprocess.run([sys.executable, str(CLI), *args],
                                capture_output=True, cwd=self.root)
        self.assertEqual(result.returncode, status, result.stderr)
        return result.stdout

    def test_unicode_order_and_duplicates(self):
        (self.root / "b.txt").write_bytes(b"second")
        data = self.cli("a.py", "b.txt", "a.py").decode()
        self.assertEqual(data.count("नमस्ते"), 1)
        self.assertLess(data.index("नमस्ते"), data.index("second"))
        self.assertNotIn("\r", data)

    def test_budget_counts_fences(self):
        n = len(self.cli("a.py"))
        self.assertEqual(len(self.cli("a.py", "--budget", str(n))), n)
        self.assertFalse(self.cli("a.py", "--budget", str(n - 1), status=2))

    def test_no_partial_output(self):
        for name, data in [(".env.local", b"hidden"), ("cert.pem", b"hidden"),
                           ("bad.py", b"API_KEY='dummy'"), ("x", b"\x00"),
                           ("y", b"\xff"), ("z", b"-----BEGIN PRIVATE KEY-----")]:
            with self.subTest(file=name):
                (self.root / name).write_bytes(data)
                self.assertFalse(self.cli("a.py", name, status=2))

    def test_traversal(self):
        self.cli("../outside.txt", status=2)
        self.cli(str(self.root / "a.py"), status=2)

    def test_preview_and_exclusive_write(self):
        dest = self.root / "out.md"
        self.assertFalse(self.cli("a.py", "--preview", "-o", "out.md"))
        self.assertFalse(dest.exists())
        self.cli("a.py", "-o", "out.md")
        self.cli("a.py", "-o", "out.md", status=2)
        self.assertEqual(dest.read_bytes(), self.cli("a.py"))

    def test_excerpt_preserves_positions(self):
        (self.root / "large").write_bytes(b"x" * 4096 + b"\r\none\r\n\r\nthree")
        data = self.cli("--budget", "120", "--lines", "2:4", "--number", "large")
        self.assertIn(b"2 | one\n3 | \n4 | three\n", data)
        self.assertNotIn(b"xxxx", data)

    def test_invalid_ranges(self):
        for span in ["0:1", "1:", "3:2", "1:2", "1:1:1"]:
            with self.subTest(span=span):
                self.assertFalse(self.cli("--lines", span, "a.py", status=2))
        self.cli("--lines", "1:1", "a.py", "a.py", status=2)

    def test_scan_entire_excerpt_source(self):
        (self.root / "cfg").write_bytes(b"ok\npassword=example\n")
        self.assertFalse(self.cli("--lines", "1:1", "cfg", status=2))

    def test_json_preview(self):
        data = self.cli("--json", "--number", "a.py", "-o", "new.md")
        report = json.loads(data)
        size = len(self.cli("--number", "a.py"))
        self.assertEqual(report["files"], [{"path": "a.py", "bytes": size}])
        self.assertEqual(report["bytes"], size)
        self.assertFalse((self.root / "new.md").exists())
        self.assertNotIn(b"print", data)

    def test_standard_markdown_language_names(self):
        for name, language in [
            ("script.py", "python"), ("script.PY", "python"),
            ("script.js", "javascript"), ("script.JS", "javascript"),
            ("script.ts", "typescript"), ("script.TS", "typescript"),
            ("doc.Tx-T", "txt"), ("README", ""),
        ]:
            with self.subTest(file=name):
                (self.root / name).write_bytes(b"example\n")
                lines = self.cli(name).decode().splitlines()
                self.assertEqual(lines[2], chr(96) * 3 + language)

    def test_nested_markdown(self):
        tick = chr(96)
        (self.root / "doc.md").write_text(tick * 4)
        self.assertIn(tick * 5 + "md", self.cli("doc.md").decode())


if __name__ == "__main__":
    unittest.main()
