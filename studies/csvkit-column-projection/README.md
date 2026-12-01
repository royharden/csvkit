# Synthetic csvkit column projection

This Windows Python example takes small, synthetic UTF-8 CSV input with the
header `id,category,amount`. It invokes csvkit's `csvcut` module with fixed
arguments inside an owned temporary directory and returns the `id` and
`amount` columns. For example, the sample row `a,example,2` produces
`{"header":["id","amount"],"rows":[["a","2"]]}`.

The input limit is 4096 bytes. The child process has a three-second timeout
and a 4096-byte output limit. It runs without a shell. A rejected input or
failed invocation returns `{"error":"PROJECTION_FAILED"}`.

## Run the example and tests

From the study directory, use Git and Python 3.11 on Windows. The example
uses the Python interpreter in that directory's `.venv`.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install "csvkit @ git+https://github.com/wireservice/csvkit.git@eefcd0ef72747ebf7e9086987ff267291ad877fa"
.venv\Scripts\python.exe -B -c "from projection import project_csv; print(project_csv(b'id,category,amount\na,example,2\n'))"
.venv\Scripts\python.exe -B -m unittest -v test_projection
```

Installation needs access to the public dependency repositories. The example
and the tests use local synthetic data and run offline after installation.

## Provenance

The installed csvkit source was checked against the pinned
[upstream commit](https://github.com/wireservice/csvkit/tree/eefcd0ef72747ebf7e9086987ff267291ad877fa).
Its project version at that commit is 2.2.0. The
[MIT license](../../COPYING) and [author notices](../../AUTHORS.rst)
remain in place. The study is a separate example alongside the library.
