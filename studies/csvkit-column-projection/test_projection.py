"""Bounded offline acceptance tests using synthetic data and owned temporary paths."""
import contextlib
import io
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import projection as p

DATA = b"id,category,amount\r\na,x,2\r\nb,y,3\r\n"
SENTINEL = "SENTINEL_PRIVATE_PATH_CREDENTIAL"
GOOD = {"header": ["id", "amount"], "rows": [["a", "2"], ["b", "3"]]}


class ProjectionTests(unittest.TestCase):
    def tearDown(self):
        if p.TEMP_ROOT.exists():
            self.assertEqual(list(p.TEMP_ROOT.iterdir()), [])

    def child(self, code):
        return patch.object(p, "_command", return_value=[str(p.PYTHON), "-I", "-c", code])

    def test_projection_and_original_bytes(self):
        before = bytes(DATA)
        actual = p.subprocess.Popen
        with patch.object(p.subprocess, "Popen", wraps=actual) as launched:
            self.assertEqual(p.project_csv(DATA), GOOD)
        args, kwargs = launched.call_args
        self.assertEqual(args[0][:-1], [str(p.PYTHON), "-I", "-m", "csvkit.utilities.csvcut", "-c", "id,amount"])
        self.assertIs(kwargs["shell"], False)
        self.assertEqual(DATA, before)
        self.assertEqual(Path(args[0][-1]).name, "synthetic.csv")

    def test_empty_data_keeps_header(self):
        self.assertEqual(p.project_csv(b"id,category,amount\n"), {"header": ["id", "amount"], "rows": []})

    def test_line_endings_only_comparison(self):
        self.assertEqual(p.project_csv(DATA.replace(b"\r\n", b"\n")), GOOD)
        self.assertEqual(DATA, b"id,category,amount\r\na,x,2\r\nb,y,3\r\n")

    def test_invalid_input_prevents_subprocess(self):
        cases = [b"id,category\na,x\n", b"id,amount,amount\na,2,3\n",
                 b"", b"id,category,amount\na,x\n", b'"bad', b"x" * (p.CAP + 1), "path.csv"]
        with patch.object(p.subprocess, "Popen") as launch:
            for data in cases:
                with self.subTest(data=str(data)[:30]):
                    self.assertEqual(p.project_csv(data), p.ERROR)
            launch.assert_not_called()

    def test_nonzero_stderr_redacted(self):
        with self.child(f"import sys; sys.stderr.write({SENTINEL!r}); sys.exit(7)"):
            self.assertEqual(p.project_csv(DATA), p.ERROR)

    def test_timeout_reaps_and_cleans(self):
        with self.child("import time; time.sleep(30)"), patch.object(p, "TIMEOUT", 0.25):
            self.assertEqual(p.project_csv(DATA), p.ERROR)

    def test_oversize_output(self):
        with self.child("import os; os.write(1,b'x'*100000)"):
            self.assertEqual(p.project_csv(DATA), p.ERROR)

    def test_malformed_and_empty_output(self):
        for data in (b'"unterminated', b"", b"id,amount\na,2\n", b"\xff"):
            with self.subTest(data=data), patch.object(p, "_execute", return_value=data):
                self.assertEqual(p.project_csv(DATA), p.ERROR)

    def test_exception_sentinel_never_escapes(self):
        for exception in (RuntimeError(SENTINEL), OSError(SENTINEL),
                          subprocess.TimeoutExpired(SENTINEL, 1), FileNotFoundError(SENTINEL)):
            stdout, stderr = io.StringIO(), io.StringIO()
            with patch.object(p, "_execute", side_effect=exception), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                result = p.project_csv(DATA)
            self.assertEqual(result, {"error": "PROJECTION_FAILED"})
            self.assertEqual(stdout.getvalue() + stderr.getvalue(), "")

    def test_source_bytes_checked_after_execution(self):
        def mutate(source, job):
            self.assertEqual(source.read_bytes(), DATA)
            source.write_bytes(DATA.replace(b"\r\n", b"\n"))
            return b"id,amount\na,2\nb,3\n"
        with patch.object(p, "_execute", side_effect=mutate):
            self.assertEqual(p.project_csv(DATA), p.ERROR)

    def test_category_selection_mutation_fails(self):
        original = p._command
        def mutant(source):
            command = original(source)
            command[-2] = "id,category"
            return command
        with patch.object(p, "_command", side_effect=mutant):
            self.assertEqual(p.project_csv(DATA), p.ERROR)

    def test_environment_is_job_local(self):
        code = ("import os,pathlib; "
                "assert all(os.environ[k]==str(pathlib.Path.cwd()) for k in "
                "('HOME','USERPROFILE','TEMP','TMP','TMPDIR','APPDATA','LOCALAPPDATA')); "
                "print('id,amount\\na,2\\nb,3')")
        with self.child(code):
            self.assertEqual(p.project_csv(DATA), GOOD)

    def test_containment_escape(self):
        with self.assertRaises(ValueError):
            p._trusted(p.ROOT / "outside.csv", p.TEMP_ROOT)


if __name__ == "__main__":
    unittest.main(verbosity=2)
