# CSV Key Diff

Compare CSV exports by stable row identifiers. Find changed cells, added or
removed records, and schema changes without treating reordered rows or columns
as drift. Files are read only; there are no runtime dependencies or network calls.

Python 3.11+, macOS, Linux or Windows. Examples contain synthetic data.

## Install and try

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/csv-key-diff examples/before.csv examples/after.csv --key id --ignore updated_at
```

On Windows use `.venv\Scripts\python.exe` and `.venv\Scripts\csv-key-diff.exe`.
The example deliberately exits **1** and prints:

```text
cell_changed column="plan" before_record=3 after_record=2
row_removed column=null before_record=4 after_record=null
row_added column=null before_record=null after_record=4
3 change(s).
```

Exit codes: **0** equal after ignores, **1** drift, **2** invalid arguments,
unreadable files or unsupported/ambiguous input. Errors go to stderr without
source excerpts, identifiers or file paths; invalid input produces no report.

```sh
csv-key-diff before.csv after.csv --key account --key region --format json
csv-key-diff before.csv after.csv --key id --ignore timestamp --ignore notes
csv-key-diff before.csv after.csv --key id --show-values
```

## Comparison rules

- One or more `--key COLUMN` options form a composite identity. Keys are exact,
  case sensitive strings: `01`, `1` and `1.0` are distinct. No values are trimmed
  or converted to numbers. Whitespace is significant, including in identifiers.
- Every key column must exist in both snapshots. Every key component must be
  nonempty, and the composite identity must be unique within each file. A key
  change is a removed row and an added row. Duplicate keys are rejected even if
  those rows are identical.
- Header and row order do not matter. Added/removed columns produce one
  `column_added`/`column_removed` event each, including header-only inputs.
  Common columns are compared cell by cell for matched rows. There are no
  redundant cell events for added or removed columns.
- Added and removed rows produce single `row_added`/`row_removed` events.
  Changed common cells produce `cell_changed` events. A column event and a row
  event may coexist because they describe different changes.
- `--ignore COLUMN` excludes that exact non-key column from schema, cell and
  displayed row values. Repeat to exclude several columns. The column must exist
  in at least one input; unknown ignores and ignored key columns return **2**.
- Reports are deterministic: schema events sort by column name first, then rows
  sort by composite key components, then changed cells sort by column name.
- Source record numbers include the header as record **1**. The first data row
  is record **2**. These are CSV logical records, not physical line numbers:
  quoted multiline cells count as one record. Reordered matches include both
  original and current record numbers.

## Reports and privacy

Values and identifiers are hidden by default. **Column names and source record
numbers remain visible** and can disclose information. Identity values influence
report order but are not included in paths or metadata. Errors do not echo input
data. Text reports JSON-escape strings so control characters remain printable.

`--show-values` includes complete added/removed rows (excluding ignored columns)
and old/new strings for changed cells. These can expose sensitive data. Schema
events carry no values. Ignoring columns omits those columns; it does not remove
copies of the same data stored elsewhere.

JSON reports contain `schema_version: 1`, `equal`, `change_count`, and `changes`.
Each change has `kind`, `column`, `before_record` and `after_record`. Nonapplicable
fields are null. With `--show-values`, existing sides also have `before` and/or
`after`: strings for cell changes, objects for row changes. Empty strings are
preserved. Missing sides have no value field. `change_count` includes column,
row and cell events. The tool reports differences; it does not generate patches.

## Inputs and limits

Inputs must be comma-delimited UTF-8 CSV, optionally starting with a UTF-8 BOM.
Double-quoted commas, escaped double quotes, multiline cells, LF and CRLF record
endings are supported through Python's strict CSV reader. Quotes embedded inside
unquoted fields are treated as literal characters by that reader. Delimiter
guessing, semicolon/TSV dialects, type inference and spreadsheet formulas are not
evaluated.

Headers must be unique, nonempty, and not whitespace-only. Blank data records,
ragged rows, invalid UTF-8, unterminated quotes and invalid quote endings return
**2**. A header with no data records is valid. Inputs are capped at **10 MiB**,
**100,000 data records**, and **131,072 characters per field**. Both snapshots
and the result fit in memory; a large diff can produce many events.

Read stable regular files. Symlinks are followed; there is no special-device
detection, read timeout or guarantee of a consistent snapshot during concurrent
writes. Ignoring columns does not bypass parsing or key validation. Formula-like
strings remain ordinary data, and output is text/JSON rather than a spreadsheet.

## Development

```sh
python -m pip install .
python -m unittest discover -s tests -v
python -m pip check
python scripts/smoke_install.py
```

Source-only tests can use `PYTHONPATH=src`. GitHub Actions installs and checks the
package on Linux and Windows with Python 3.11 and 3.14. The installation smoke
runs the actual module and console entry point from outside the checkout.

`core.py` owns loading, validation and comparison; `cli.py` owns arguments and
presentation. For the Python API, call `load_snapshot` for each input, then
`compare(before, after, keys=["id"], ignore=["updated_at"])`. Changes expose
`to_dict()`. Set `show_values=True` on `compare` to retain values. Snapshots
returned by the loader should be treated as read only.

Version 0.1 supports exact string comparison. Numeric tolerance, external-memory
processing, wildcard ignores and configurable CSV dialects remain optional future
work.
