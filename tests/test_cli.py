"""Real CLI subprocesses verify reports, errors and exact exit codes."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.before = self.root / "before.csv"
        self.after = self.root / "after.csv"
        self.write("id,value\nSECRET_ID,SECRET_OLD\n", "id,value\nSECRET_ID,SECRET_NEW\n")

    def write(self, before, after):
        self.before.write_bytes(before.encode("utf-8"))
        self.after.write_bytes(after.encode("utf-8"))

    def run_cli(self, *args):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
        return subprocess.run(
            [sys.executable, "-m", "csv_key_diff", str(self.before), str(self.after), *args],
            cwd=self.root, env=env, capture_output=True, text=True,
            encoding="utf-8", check=False)

    def test_json_contract_drift_and_default_privacy(self):
        result = self.run_cli("--key", "id", "--format", "json")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "schema_version": 1, "equal": False, "change_count": 1,
            "changes": [{"kind": "cell_changed", "column": "value",
                         "before_record": 2, "after_record": 2}]})
        self.assertNotIn("SECRET", result.stdout + result.stderr)

    def test_text_drift_hides_values_and_show_values_is_explicit(self):
        hidden = self.run_cli("--key", "id")
        self.assertEqual(hidden.returncode, 1, hidden.stderr)
        self.assertIn("cell_changed", hidden.stdout)
        self.assertIn("1 change(s)", hidden.stdout)
        self.assertNotIn("SECRET", hidden.stdout + hidden.stderr)
        for fmt in ["text", "json"]:
            shown = self.run_cli("--key", "id", "--format", fmt, "--show-values")
            self.assertEqual(shown.returncode, 1, shown.stderr)
            self.assertIn("SECRET_OLD", shown.stdout)
            self.assertIn("SECRET_NEW", shown.stdout)
            self.assertNotIn("SECRET_ID", shown.stdout)

    def test_reordering_and_repeated_composite_key_options_return_equal(self):
        self.write("id,region,value\na,x,1\na,y,2\n", "value,region,id\n2,y,a\n1,x,a\n")
        result = self.run_cli("--key", "id", "--key", "region", "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "schema_version": 1, "equal": True, "change_count": 0, "changes": []})

    def test_ignore_returns_zero_and_unknown_column_is_error(self):
        result = self.run_cli("--key", "id", "--ignore", "value", "--ignore", "value")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "No CSV drift.\n")
        invalid = self.run_cli("--key", "id", "--ignore", "absent", "--format", "json")
        self.assertEqual(invalid.returncode, 2)
        self.assertEqual(invalid.stdout, "")

    def test_invalid_options_or_column_selections_return_two(self):
        for args in [(), ("--key", "absent"), ("--key", "id", "--key", "id"),
                     ("--key", "id", "--ignore", "id"),
                     ("--key", "id", "--format", "xml"),
                     ("--key", "id", "--unknown")]:
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("SECRET", result.stderr)

    def test_invalid_files_or_identities_emit_no_partial_json_or_input_values(self):
        for source in ["id,value\nSECRET_ID,a\nSECRET_ID,b\n", "id,value\n,x\n",
                       'id,value\nSECRET_ID,"unfinished', "id,value\nSECRET_ID\n"]:
            with self.subTest(source=source):
                self.after.write_text(source, encoding="utf-8")
                result = self.run_cli("--key", "id", "--format", "json")
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("SECRET", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
        self.after.unlink()
        self.assertEqual(self.run_cli("--key", "id").returncode, 2)

    def test_text_escapes_control_characters_in_column_names_and_values(self):
        self.write('id,"value\n\u001b[31m"\na,old\n',
                   'id,"value\n\u001b[31m"\na,"new\n\u001b[0m"\n')
        result = self.run_cli("--key", "id", "--show-values")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn("\x1b", result.stdout)
        self.assertIn("\\u001b", result.stdout)
        self.assertIn("\\n", result.stdout)

    def test_version_succeeds_without_required_files_or_keys(self):
        result = self.run_cli("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout.strip(), r"^\d+\.\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
