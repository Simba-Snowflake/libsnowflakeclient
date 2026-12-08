import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "run_with_test_secrets.py"


class TestRunWithTestSecrets(unittest.TestCase):
    def run_wrapper(self, settings, key="", command=None):
        env = os.environ.copy()
        env.update(
            GITHUB_ACTIONS="true",
            TEST_CONNECTION_JSON=json.dumps({"testconnection": settings}),
            TEST_PRIVATE_KEY=key,
        )
        return subprocess.run(
            [sys.executable, str(SCRIPT), *(command or [sys.executable, "-c", "pass"])],
            env=env, text=True, capture_output=True,
        )

    def test_key_and_values_are_passed_without_shell_interpretation(self):
        settings = {
            "SNOWFLAKE_TEST_ACCOUNT": "account",
            "SNOWFLAKE_TEST_USER": "user",
            "SNOWFLAKE_TEST_PRIVATE_KEY_FILE": "old/path.p8",
            "SNOWFLAKE_TEST_PRIVATE_KEY_PWD": "a $'!& value",
            "SNOWFLAKE_TEST_PORT": 443,
            "CLOUD_PROVIDER": "AWS",
        }
        with tempfile.TemporaryDirectory() as directory:
            result_path = Path(directory) / "result.json"
            command = [
                sys.executable, "-c",
                "import json, os, pathlib, sys; "
                "p = pathlib.Path(os.environ['SNOWFLAKE_TEST_PRIVATE_KEY_FILE']); "
                "pathlib.Path(sys.argv[1]).write_text(json.dumps({"
                "'key': p.read_text(), 'path': str(p), "
                "'password': os.environ['SNOWFLAKE_TEST_PRIVATE_KEY_PWD'], "
                "'port': os.environ['SNOWFLAKE_TEST_PORT'], "
                "'raw': 'TEST_CONNECTION_JSON' in os.environ}))",
                str(result_path),
            ]
            result = self.run_wrapper(settings, "key\ncontent\n", command)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result_path.read_text())
            self.assertEqual(data["key"], "key\ncontent\n")
            self.assertEqual(data["password"], "a $'!& value")
            self.assertEqual(data["port"], "443")
            self.assertFalse(data["raw"])
            self.assertFalse(Path(data["path"]).exists())

    def test_password_fallback_removes_stale_key_path_and_propagates_exit(self):
        settings = {
            "SNOWFLAKE_TEST_ACCOUNT": "account", "SNOWFLAKE_TEST_USER": "user",
            "SNOWFLAKE_TEST_PASSWORD": "password",
            "SNOWFLAKE_TEST_PRIVATE_KEY_FILE": "missing.p8",
        }
        result = self.run_wrapper(settings, command=[
            sys.executable, "-c",
            "import os, sys; sys.exit(7 if 'SNOWFLAKE_TEST_PRIVATE_KEY_FILE' not in os.environ else 8)",
        ])
        self.assertEqual(result.returncode, 7)

    def test_missing_credentials_and_invalid_settings_fail(self):
        settings = {"SNOWFLAKE_TEST_ACCOUNT": "account", "SNOWFLAKE_TEST_USER": "user"}
        self.assertNotEqual(self.run_wrapper(settings).returncode, 0)
        settings["PATH"] = "invalid"
        result = self.run_wrapper(settings, "key")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("configuration error", result.stderr)


if __name__ == "__main__":
    unittest.main()
