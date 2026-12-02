"""Behavioral tests for strict imports and identity-based export comparisons."""

from copy import deepcopy
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from csv_key_diff import InputError, compare, load_snapshot


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "input.csv"

    def load(self, source):
        self.path.write_bytes(source if isinstance(source, bytes) else source.encode("utf-8"))
        return load_snapshot(self.path)

    def test_bom_crlf_quotes_multiline_and_exact_string_values(self):
        snapshot = self.load('\ufeffid, text ,code\r\nx,"first\r\nsecond, ""quoted""",001\r\n')
        self.assertEqual(snapshot.columns, ("id", " text ", "code"))
        self.assertEqual(snapshot.records, ({
            "id": "x", " text ": 'first\r\nsecond, "quoted"', "code": "001"},))

    def test_header_only_input_is_valid(self):
        snapshot = self.load("id,value\n")
        self.assertEqual(snapshot.columns, ("id", "value"))
        self.assertEqual(snapshot.records, ())

    def test_empty_blank_or_duplicate_headers_are_rejected(self):
        for source in ["", "\n", ",value\n", "id, \n", "id,id\n", 'id,"id"\n']:
            with self.subTest(source=source), self.assertRaises(InputError):
                self.load(source)

    def test_ragged_and_blank_data_records_are_rejected(self):
        for source in ["id,value\nx\n", "id,value\nx,1,extra\n", "id,value\n\n", "id\n\n"]:
            with self.subTest(source=source), self.assertRaises(InputError):
                self.load(source)

    def test_malformed_utf8_or_quoted_csv_is_rejected(self):
        for source in [b"id,value\nx,\xff\n", 'id,value\nx,"unfinished\n',
                       'id,value\nx,"closed"unexpected\n']:
            with self.subTest(source=source), self.assertRaises(InputError):
                self.load(source)

    def test_missing_or_directory_path_is_a_clean_input_error(self):
        for path in [self.path, self.path.parent]:
            with self.subTest(path=path), self.assertRaises(InputError):
                load_snapshot(path)

    def test_byte_read_is_bounded_and_boundary_is_inclusive(self):
        source = b"id,value\nx,one\n"
        with patch("csv_key_diff.core.MAX_BYTES", len(source)):
            self.assertEqual(len(self.load(source).records), 1)
            with self.assertRaises(InputError):
                self.load(source + b"y,two\n")

    def test_field_character_boundary(self):
        field = "x" * 131_072
        self.assertEqual(self.load("id,value\na," + field + "\n").records[0]["value"], field)
        with self.assertRaises(InputError):
            self.load("id,value\na," + field + "x\n")

    def test_data_record_count_boundary(self):
        source = "id\n" + "a\n" * 100_000
        self.assertEqual(len(self.load(source).records), 100_000)
        with self.assertRaises(InputError):
            self.load(source + "a\n")


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.counter = 0

    def snapshot(self, columns, records=()):
        self.counter += 1
        path = self.root / f"input-{self.counter}.csv"
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(columns)
        writer.writerows(records)
        path.write_bytes(buffer.getvalue().encode("utf-8"))
        return load_snapshot(path)

    def diff(self, before, after, **kwargs):
        return [change.to_dict() for change in compare(before, after, keys=["id"], **kwargs)]

    def test_row_and_header_order_do_not_cause_drift(self):
        before = self.snapshot(["id", "value"], [["a", "1"], ["b", "2"]])
        after = self.snapshot(["value", "id"], [["2", "b"], ["1", "a"]])
        self.assertEqual(self.diff(before, after), [])

    def test_changed_cells_have_real_records_after_reorder(self):
        before = self.snapshot(["id", "value"], [["a", "old"], ["b", "same"]])
        after = self.snapshot(["id", "value"], [["b", "same"], ["a", "new"]])
        self.assertEqual(self.diff(before, after), [{
            "kind": "cell_changed", "column": "value", "before_record": 2, "after_record": 3}])

    def test_record_numbers_count_multiline_records_once(self):
        before = self.snapshot(["id", "value"], [["a", "first\nsecond\nthird"], ["b", "old"]])
        after = self.snapshot(["id", "value"], [["a", "first\nsecond\nthird"], ["b", "new"]])
        change = self.diff(before, after)[0]
        self.assertEqual((change["before_record"], change["after_record"]), (3, 3))

    def test_composite_identity_is_exact_tuple_not_joined_text(self):
        before = self.snapshot(["id", "region", "value"],
                               [["a|b", "c", "1"], ["a", "b|c", "2"]])
        after = self.snapshot(["id", "region", "value"],
                              [["a", "b|c", "2"], ["a|b", "c", "1"]])
        self.assertEqual(compare(before, after, keys=["id", "region"]), [])
        with self.assertRaises(InputError):
            compare(before, after, keys=["id", "value", "region", "id"])

    def test_schema_changes_are_sorted_once_before_row_events(self):
        before = self.snapshot(["id", "a", "z", "common"], [["a", "old", "old", "1"]])
        after = self.snapshot(["id", "b", "y", "common"], [["a", "new", "new", "2"]])
        changes = self.diff(before, after)
        self.assertEqual([(c["kind"], c["column"]) for c in changes], [
            ("column_removed", "a"), ("column_added", "b"),
            ("column_added", "y"), ("column_removed", "z"), ("cell_changed", "common")])
        self.assertTrue(all(c["before_record"] is None and c["after_record"] is None
                            for c in changes[:4]))

    def test_header_only_snapshots_still_report_schema_changes(self):
        before = self.snapshot(["id", "old"])
        after = self.snapshot(["new", "id"])
        self.assertEqual([(c["kind"], c["column"]) for c in self.diff(before, after)],
                         [("column_added", "new"), ("column_removed", "old")])

    def test_rows_are_atomic_and_sort_by_composite_key_then_column(self):
        before = self.snapshot(["id", "region", "z", "a"],
                               [["b", "x", "old", "old"], ["a", "z", "gone", "gone"]])
        after = self.snapshot(["id", "region", "z", "a"],
                              [["c", "x", "new", "new"], ["b", "x", "new", "new"]])
        changes = [c.to_dict() for c in compare(before, after, keys=["id", "region"])]
        self.assertEqual([(c["kind"], c["column"], c["before_record"], c["after_record"])
                          for c in changes], [
            ("row_removed", None, 3, None), ("cell_changed", "a", 2, 3),
            ("cell_changed", "z", 2, 3), ("row_added", None, None, 2)])

    def test_key_change_is_row_replacement(self):
        before = self.snapshot(["id", "value"], [["old", "same"]])
        after = self.snapshot(["id", "value"], [["new", "same"]])
        self.assertEqual([c["kind"] for c in self.diff(before, after)], ["row_added", "row_removed"])

    def test_cell_spelling_case_and_spaces_are_preserved(self):
        before = self.snapshot(["id", "number", "text"], [["a", "01", " Value "]])
        after = self.snapshot(["id", "number", "text"], [["a", "1", " value "]])
        changes = self.diff(before, after, show_values=True)
        self.assertEqual([(c["column"], c["before"], c["after"]) for c in changes],
                         [("number", "01", "1"), ("text", " Value ", " value ")])
        same_space_key = self.snapshot(["id", "number", "text"], [[" ", "1", "a"]])
        self.assertEqual(self.diff(same_space_key, same_space_key), [])

    def test_ignores_cover_cells_schema_and_displayed_row_values(self):
        before = self.snapshot(["id", "updated", "old"], [["a", "SECRET_OLD", "gone"]])
        after = self.snapshot(["id", "updated", "new"], [["b", "SECRET_NEW", "added"]])
        changes = self.diff(before, after, ignore=["updated", "old", "new", "updated"],
                            show_values=True)
        self.assertEqual(changes, [
            {"kind": "row_removed", "column": None, "before_record": 2,
             "after_record": None, "before": {"id": "a"}},
            {"kind": "row_added", "column": None, "before_record": None,
             "after_record": 2, "after": {"id": "b"}},
        ])

    def test_invalid_key_or_ignore_selection_fails_for_equal_documents(self):
        snapshot = self.snapshot(["id", "value"], [["a", "1"]])
        options = [
            {"keys": []}, {"keys": ["id", "id"]}, {"keys": ["missing"]},
            {"keys": ["id"], "ignore": ["id"]},
            {"keys": ["id"], "ignore": ["missing"]},
        ]
        for kwargs in options:
            with self.subTest(kwargs=kwargs), self.assertRaises(InputError):
                compare(snapshot, snapshot, **kwargs)
        other = self.snapshot(["value"], [["1"]])
        with self.assertRaises(InputError):
            compare(snapshot, other, keys=["id"])

    def test_empty_and_duplicate_composite_keys_rejected_on_either_side(self):
        valid = self.snapshot(["id", "region"], [["a", "one"]])
        invalid_records = [[["", "one"]], [["a", ""]],
                           [["SECRET_ID", "one"], ["SECRET_ID", "one"]]]
        for records in invalid_records:
            invalid = self.snapshot(["id", "region"], records)
            for before, after in [(valid, invalid), (invalid, valid)]:
                with self.subTest(records=records), self.assertRaises(InputError) as error:
                    compare(before, after, keys=["id", "region"])
                self.assertNotIn("SECRET_ID", str(error.exception))

    def test_default_reports_hide_values_and_comparison_does_not_mutate(self):
        before = self.snapshot(["id", "value"], [["SECRET_ID", "SECRET_OLD"]])
        after = self.snapshot(["id", "value"], [["SECRET_ID", "SECRET_NEW"]])
        originals = deepcopy((before.records, after.records))
        changes = self.diff(before, after)
        self.assertNotIn("SECRET", json.dumps(changes))
        self.assertEqual(set(changes[0]), {"kind", "column", "before_record", "after_record"})
        self.assertEqual((before.records, after.records), originals)
        self.assertEqual(self.diff(before, after), changes)


if __name__ == "__main__":
    unittest.main()
