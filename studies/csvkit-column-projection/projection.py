"""Bounded local csvcut integration. Accept CSV bytes, never flags or paths."""
import csv
import io
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import threading

ROOT = Path(__file__).resolve().parent
PYTHON = ROOT / ".venv/Scripts/python.exe"
TEMP_ROOT = ROOT / ".runtime"
CAP = 4096
TIMEOUT = 3
ERROR = {"error": "PROJECTION_FAILED"}


def _trusted(path, root):
    """Reject containment escapes and Windows junctions as well as symlinks."""
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError()
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ValueError()
        try:
            attributes = getattr(part.lstat(), "st_file_attributes", 0)
        except FileNotFoundError:
            continue
        if attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError()


def _command(source):
    return [str(PYTHON), "-I", "-m", "csvkit.utilities.csvcut", "-c", "id,amount", str(source)]


def _execute(source, job):
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    env.update({k: str(job) for k in ("HOME", "USERPROFILE", "TEMP", "TMP", "TMPDIR", "APPDATA", "LOCALAPPDATA")})
    env.update(PYTHONUTF8="1", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    output = bytearray()
    failed = []
    process = subprocess.Popen(_command(source), shell=False, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               cwd=job, env=env)

    def drain():
        try:
            while len(output) <= CAP:
                chunk = os.read(process.stdout.fileno(), min(1024, CAP + 1 - len(output)))
                if not chunk:
                    break
                output.extend(chunk)
                if len(output) > CAP:
                    process.kill()
                    break
        except Exception:
            failed.append(True)

    reader = threading.Thread(target=drain)
    reader.start()
    try:
        code = process.wait(timeout=TIMEOUT)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=TIMEOUT)
        reader.join(timeout=TIMEOUT)
        process.stdout.close()
    if reader.is_alive() or failed or code != 0 or len(output) > CAP:
        raise ValueError()
    return bytes(output)


def _parse(data):
    return list(csv.reader(io.StringIO(data.decode("utf-8"), newline=""), strict=True))


def project_csv(data):
    """Return parsed id/amount columns or exactly the fixed error envelope."""
    try:
        if not isinstance(data, bytes) or len(data) > CAP:
            raise ValueError()
        rows = _parse(data)
        # Validate before even constructing a subprocess or writing a fixture.
        if not rows or len(set(rows[0])) != len(rows[0]) or rows[0] != ["id", "category", "amount"]:
            raise ValueError()
        if any(len(row) != 3 for row in rows[1:]):
            raise ValueError()
        expected = [["id", "amount"], *[[row[0], row[2]] for row in rows[1:]]]
        _trusted(TEMP_ROOT, ROOT)
        TEMP_ROOT.mkdir(exist_ok=True)
        # TemporaryDirectory cleans only its newly created job, including failures.
        with tempfile.TemporaryDirectory(prefix="projection-", dir=TEMP_ROOT) as owned:
            job = Path(owned)
            _trusted(job, TEMP_ROOT)
            source = job / "synthetic.csv"
            source.write_bytes(data)
            _trusted(source, job)
            result = _execute(source, job)
            _trusted(source, job)
            if source.read_bytes() != data or _parse(result) != expected:
                raise ValueError()
            return {"header": expected[0], "rows": expected[1:]}
    except Exception:
        # No stderr, exception string, path or chained exception reaches callers.
        return ERROR.copy()
