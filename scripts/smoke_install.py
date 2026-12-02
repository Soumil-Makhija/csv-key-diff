"""Verify a built installation outside the source checkout."""

import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile


def main():
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    console = Path(sysconfig.get_path("scripts")) / (
        "csv-key-diff.exe" if os.name == "nt" else "csv-key-diff")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "before.csv").write_text("id,plan\na,basic\nb,basic\n", encoding="utf-8")
        (root / "after.csv").write_text("plan,id\npro,b\nbasic,a\n", encoding="utf-8")
        args = ["before.csv", "after.csv", "--key", "id", "--format", "json"]
        for entry in ([sys.executable, "-I", "-m", "csv_key_diff"], [str(console)]):
            result = subprocess.run(entry + args, cwd=root, env=env, capture_output=True,
                                    text=True, encoding="utf-8", check=False)
            assert result.returncode == 1, (result.returncode, result.stderr)
            payload = json.loads(result.stdout)
            assert payload == {
                "schema_version": 1, "equal": False, "change_count": 1,
                "changes": [{"kind": "cell_changed", "column": "plan",
                             "before_record": 3, "after_record": 2}],
            }, payload
        equal = subprocess.run([str(console)] + args + ["--ignore", "plan"],
                               cwd=root, env=env, capture_output=True, text=True,
                               encoding="utf-8", check=False)
        assert equal.returncode == 0, equal.stderr
        assert json.loads(equal.stdout)["equal"] is True, equal.stdout
        (root / "after.csv").write_text("id,plan\nb,x\nb,y\n", encoding="utf-8")
        invalid = subprocess.run([str(console)] + args, cwd=root, env=env,
                                 capture_output=True, text=True, encoding="utf-8", check=False)
        assert invalid.returncode == 2, invalid
        assert invalid.stdout == "" and "Traceback" not in invalid.stderr, invalid
    print("Installed module and console smoke passed outside checkout; exits 0/1/2 verified.")


if __name__ == "__main__":
    main()
