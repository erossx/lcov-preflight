#!/usr/bin/env python3
"""Check the preflight CLI against unmodified LCOV produced by Node 24.

Run from any directory: python3 scripts/test_generated_lcov.py
Requires Python, git, and Node >=24 already installed; installs nothing.
All generated code, Git state, and coverage reports live in a temporary folder.
"""

import json
import pathlib
import shutil
import subprocess
import sys
import tempfile


CLI = pathlib.Path(__file__).resolve().parents[1] / "lcov_preflight.py"


def run(args, cwd):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=60)


def checked(args, cwd):
    result = run(args, cwd)
    assert result.returncode == 0, (
        f"Command failed ({result.returncode}): {args!r}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    return result.stdout


def generate(node, cwd, test_paths, destination, expected_sources):
    result = subprocess.run(
        [node, "--test", "--experimental-test-coverage", "--test-reporter=lcov", *test_paths],
        cwd=cwd, capture_output=True, timeout=60,
    )
    assert result.returncode == 0, f"Node tests failed:\n{result.stdout}\n{result.stderr}"
    # Persist exactly the reporter output: never replace SF paths or synthesize LCOV.
    destination.write_bytes(result.stdout)
    lcov = result.stdout.decode("utf-8")
    actual_sources = [line[3:] for line in lcov.splitlines() if line.startswith("SF:")]
    assert sorted(actual_sources) == sorted(expected_sources), (
        f"Unexpected native Node LCOV source paths: {actual_sources!r}; "
        f"expected {expected_sources!r}\n{result.stdout}"
    )
    assert lcov.count("end_of_record") == len(expected_sources), lcov
    assert any(line.startswith("DA:") for line in lcov.splitlines()), lcov


def check_cli(root, report, expected_exit, expected_status, expected_paths, source_status):
    result = run(
        [sys.executable, str(CLI), "--root", str(root), "--report", str(report), "--format", "json"],
        root,
    )
    assert result.returncode == expected_exit, (
        f"Unexpected CLI exit {result.returncode}, wanted {expected_exit}:\n"
        f"{result.stdout}\n{result.stderr}"
    )
    payload = json.loads(result.stdout)
    assert payload["status"] == expected_status, payload
    sources = payload["reports"][0]["sources"]
    assert sorted(item["path"] for item in sources) == sorted(expected_paths), payload
    for item in sources:
        assert item["status"] == source_status, item
        if source_status == "ambiguous":
            assert sorted(item["candidates"]) == [
                "packages/one/src/index.js", "packages/two/src/index.js"
            ], item


def main():
    node = shutil.which("node")
    git = shutil.which("git")
    assert node and git, "Install Node >=24 and git before running this integration test."
    assert CLI.is_file(), f"CLI not found: {CLI}"
    version = checked([node, "--version"], CLI.parent).strip()
    assert int(version.lstrip("v").split(".")[0]) >= 24, f"Node >=24 required; found {version}"
    with tempfile.TemporaryDirectory(prefix="lcov-preflight-node-") as temporary:
        root = pathlib.Path(temporary).resolve()
        checked([git, "init", "--quiet"], root)
        for name in ("one", "two"):
            package = root / "packages" / name
            (package / "src").mkdir(parents=True)
            (package / "src" / "index.js").write_text(
                "exports.double = value => value * 2;\n", encoding="utf-8"
            )
            (package / "index.test.cjs").write_text(
                "const { test } = require('node:test');\n"
                "const assert = require('node:assert/strict');\n"
                "const { double } = require('./src/index.js');\n"
                "test('doubles a value', () => assert.equal(double(3), 6));\n",
                encoding="utf-8",
            )
        checked([git, "add", "--", "packages"], root)
        for name in ("one", "two"):
            report = root / f"{name}.lcov"
            generate(node, root / "packages" / name, ["index.test.cjs"], report, ["src/index.js"])
            check_cli(root, report, 1, "fail", ["src/index.js"], "ambiguous")
        full_paths = [f"packages/{name}/src/index.js" for name in ("one", "two")]
        report = root / "root.lcov"
        generate(
            node, root, [f"packages/{name}/index.test.cjs" for name in ("one", "two")],
            report, full_paths,
        )
        check_cli(root, report, 0, "pass", full_paths, "matched")
    print(f"PASS ({version}): two native package reports are ambiguous; native root report matches.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
