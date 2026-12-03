#!/usr/bin/env python3
"""Run a CI test command with connection settings from environment secrets."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def fail(message):
    print(f"Test secret configuration error: {message}", file=sys.stderr)
    return 1


def mask(value):
    for line in value.splitlines():
        if line:
            print(f"::add-mask::{line.replace('%', '%25').replace(chr(13), '%0D')}", flush=True)


def main():
    if len(sys.argv) < 2:
        return fail("no test command supplied")

    raw = os.environ.get("TEST_CONNECTION_JSON", "")
    if not raw:
        return fail("TEST_CONNECTION_JSON is missing")
    try:
        settings = json.loads(raw)["testconnection"]
    except (ValueError, KeyError, TypeError):
        return fail("TEST_CONNECTION_JSON must contain a testconnection object")
    if not isinstance(settings, dict) or not all(
        isinstance(k, str) and (k == "CLOUD_PROVIDER" or re.fullmatch(r"SNOWFLAKE_TEST_[A-Z0-9_]+", k))
        and isinstance(v, (str, int, float, bool)) and "\0" not in str(v)
        for k, v in settings.items()
    ):
        return fail("testconnection must contain scalar SNOWFLAKE_TEST_* values")
    settings = {
        k: (v if isinstance(v, str) else json.dumps(v))
        for k, v in settings.items() if k != "CLOUD_PROVIDER"
    }
    if not settings.get("SNOWFLAKE_TEST_ACCOUNT") or not settings.get("SNOWFLAKE_TEST_USER"):
        return fail("testconnection must include SNOWFLAKE_TEST_ACCOUNT and SNOWFLAKE_TEST_USER")

    private_key = os.environ.get("TEST_PRIVATE_KEY", "")
    if not private_key and not settings.get("SNOWFLAKE_TEST_PASSWORD"):
        return fail("TEST_PRIVATE_KEY or SNOWFLAKE_TEST_PASSWORD is required")
    if "\0" in private_key:
        return fail("TEST_PRIVATE_KEY contains an invalid character")

    if os.environ.get("GITHUB_ACTIONS"):
        for value in settings.values():
            mask(value)
        mask(private_key)

    env = os.environ.copy()
    env.pop("TEST_CONNECTION_JSON", None)
    env.pop("TEST_PRIVATE_KEY", None)
    env.update(settings)
    env["SNOWFLAKE_TEST_CA_BUNDLE_FILE"] = str(Path(__file__).resolve().parent.parent / "cacert.pem")

    with tempfile.TemporaryDirectory(prefix="snowflake-test-") as directory:
        if private_key:
            key_path = Path(directory) / "private_key.p8"
            fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as key_file:
                key_file.write(private_key)
            env["SNOWFLAKE_TEST_PRIVATE_KEY_FILE"] = str(key_path)
        else:
            env.pop("SNOWFLAKE_TEST_PRIVATE_KEY_FILE", None)
        command = sys.argv[1:]
        if os.name == "nt" and command[0].lower().endswith((".bat", ".cmd")):
            command = [os.environ["COMSPEC"], "/d", "/c", *command]
        return subprocess.call(command, env=env)


if __name__ == "__main__":
    sys.exit(main())
