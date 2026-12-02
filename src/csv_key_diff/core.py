"""Strict CSV snapshots and deterministic comparisons without modifying inputs."""

import csv
from dataclasses import dataclass
import io
from pathlib import Path
from typing import Iterable

MAX_BYTES = 10 * 1024 * 1024
MAX_RECORDS = 100_000
MAX_FIELD_CHARS = 131_072


class InputError(ValueError):
    """An input or column selection is unsupported or ambiguous."""


@dataclass(frozen=True)
class Snapshot:
    columns: tuple[str, ...]
    records: tuple[dict[str, str], ...]


def load_snapshot(path: str | Path) -> Snapshot:
    """Read bounded, comma-delimited UTF-8 CSV with an optional initial BOM."""
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    except (OSError, ValueError):
        raise InputError("cannot read input file") from None
    if len(raw) > MAX_BYTES:
        raise InputError("input exceeds 10 MiB limit")
    try:
        source = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InputError("input is not valid UTF-8") from None
    reader = csv.reader(io.StringIO(source, newline=""), strict=True)
    try:
        columns = next(reader, [])
        if not columns or any(not name.strip() for name in columns):
            raise InputError("CSV requires nonempty column names")
        if len(set(columns)) != len(columns):
            raise InputError("CSV contains duplicate column names")
        if any(len(name) > MAX_FIELD_CHARS for name in columns):
            raise InputError("CSV field exceeds 131072 characters")
        records = []
        for cells in reader:
            if len(records) >= MAX_RECORDS:
                raise InputError("CSV exceeds 100000 data records")
            if len(cells) != len(columns):
                raise InputError("CSV record width differs from its header")
            if any(len(cell) > MAX_FIELD_CHARS for cell in cells):
                raise InputError("CSV field exceeds 131072 characters")
            records.append(dict(zip(columns, cells)))
    except csv.Error:
        # Parser errors can contain source information; expose a generic reason.
        raise InputError("invalid CSV or field exceeds parser limits") from None
    return Snapshot(tuple(columns), tuple(records))


@dataclass(frozen=True)
class Change:
    kind: str
    column: str | None = None
    before_record: int | None = None
    after_record: int | None = None
    before: str | dict[str, str] | None = None
    after: str | dict[str, str] | None = None

    def to_dict(self) -> dict:
        result = {
            "kind": self.kind, "column": self.column,
            "before_record": self.before_record, "after_record": self.after_record,
        }
        if self.before is not None:
            result["before"] = self.before
        if self.after is not None:
            result["after"] = self.after
        return result


def _index(snapshot: Snapshot, keys: tuple[str, ...]) -> dict:
    result = {}
    for number, record in enumerate(snapshot.records, start=2):
        identity = tuple(record[key] for key in keys)
        if any(value == "" for value in identity):
            raise InputError("key columns must not contain empty values")
        if identity in result:
            raise InputError("CSV contains duplicate composite keys")
        result[identity] = (number, record)
    return result


def compare(
    before: Snapshot, after: Snapshot, *, keys: Iterable[str],
    ignore: Iterable[str] = (), show_values: bool = False,
) -> list[Change]:
    """Match exact string keys; record numbers include the header as record 1.

    Column changes precede row changes. Rows sort by composite identity; changed
    columns sort by name. Only explicit value display retains input values.
    """
    keys, ignored = tuple(keys), tuple(ignore)
    if not keys or any(not isinstance(key, str) for key in keys):
        raise InputError("at least one string key column is required")
    if len(set(keys)) != len(keys):
        raise InputError("key columns must not be repeated")
    if any(not isinstance(column, str) for column in ignored):
        raise InputError("ignored column names must be strings")
    old_columns, new_columns = set(before.columns), set(after.columns)
    if not set(keys) <= old_columns & new_columns:
        raise InputError("key columns must exist in both snapshots")
    if not set(ignored) <= old_columns | new_columns:
        raise InputError("ignored columns must exist in at least one snapshot")
    if set(keys) & set(ignored):
        raise InputError("key columns cannot be ignored")
    old_rows, new_rows = _index(before, keys), _index(after, keys)
    old_columns -= set(ignored)
    new_columns -= set(ignored)
    changes = [Change("column_removed" if column in old_columns else "column_added", column)
               for column in sorted(old_columns ^ new_columns)]
    common = sorted(old_columns & new_columns)

    def visible(record: dict[str, str]) -> dict[str, str]:
        return {name: record[name] for name in sorted(record) if name not in ignored}

    for identity in sorted(old_rows.keys() | new_rows.keys()):
        if identity not in old_rows:
            number, record = new_rows[identity]
            changes.append(Change("row_added", after_record=number,
                                  after=visible(record) if show_values else None))
        elif identity not in new_rows:
            number, record = old_rows[identity]
            changes.append(Change("row_removed", before_record=number,
                                  before=visible(record) if show_values else None))
        else:
            old_number, old_record = old_rows[identity]
            new_number, new_record = new_rows[identity]
            for column in common:
                if old_record[column] != new_record[column]:
                    changes.append(Change(
                        "cell_changed", column, old_number, new_number,
                        old_record[column] if show_values else None,
                        new_record[column] if show_values else None,
                    ))
    return changes
