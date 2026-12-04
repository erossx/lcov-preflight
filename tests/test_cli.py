"""Black-box CLI tests; fixtures need Git but no repository commits."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "lcov_preflight.py"


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "repo"
        self.root.mkdir()
        self.git("init", "--quiet")

    def git(self, *args):
        return subprocess.run(
            ["git", "-C", str(self.root), *args],
            check=True, capture_output=True, text=True,
        )

    def source(self, name, tracked=True):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("export const value = 1;\n", encoding="utf-8")
        if tracked:
            self.git("add", "--", name)
        return path

    def report(self, *sources, name="coverage/lcov.info"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "".join("TN:\nSF:" + source + "\nDA:1,1\nend_of_record\n"
                    for source in sources),
            encoding="utf-8",
        )
        return path

    def run_cli(self, *args, root=None, cwd=None):
        command = [sys.executable, str(CLI)]
        if root is not None:
            command.extend(["--root", str(root)])
        command.extend(args)
        return subprocess.run(
            command, cwd=cwd or self.root, capture_output=True,
            text=True, encoding="utf-8", timeout=20,
        )

    def result(self, expected_exit, *args, root=None):
        process = self.run_cli("--format", "json", *args, root=root)
        self.assertEqual(process.returncode, expected_exit,
                         msg=process.stdout + process.stderr)
        payload = json.loads(process.stdout)
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["status"],
                         {0: "pass", 1: "fail", 2: "error"}[expected_exit])
        return payload

    def test_default_root_and_report_exact_match(self):
        self.source("src/index.ts")
        self.report("src/index.ts")
        payload = self.result(0)
        report = payload["reports"][0]
        self.assertEqual(report["status"], "pass")
        source = report["sources"][0]
        self.assertEqual(source["path"], "src/index.ts")
        self.assertEqual(source["line"], 2)
        self.assertEqual(source["status"], "matched")
        self.assertIsInstance(source["candidates"], list)

    def test_missing_report_does_not_create_directories(self):
        self.source("src/index.ts")
        payload = self.result(1)
        self.assertEqual(payload["reports"][0]["status"], "missing")
        self.assertFalse((self.root / "coverage").exists())

    def test_empty_and_no_source_reports_are_empty(self):
        report = self.report()
        for contents in ("", "TN:\nend_of_record\n"):
            with self.subTest(contents=contents):
                report.write_text(contents, encoding="utf-8")
                payload = self.result(1)
                self.assertEqual(payload["reports"][0]["status"], "empty")

    def test_equal_suffix_candidates_are_ambiguous(self):
        self.source("packages/one/src/index.ts")
        self.source("packages/two/src/index.ts")
        self.report("src/index.ts")
        source = self.result(1)["reports"][0]["sources"][0]
        self.assertEqual(source["status"], "ambiguous")
        self.assertEqual(len(source["candidates"]), 2)

    def test_exact_match_wins_over_suffix_candidates(self):
        self.source("src/index.ts")
        self.source("packages/one/src/index.ts")
        self.source("packages/two/src/index.ts")
        self.report("src/index.ts")
        source = self.result(0)["reports"][0]["sources"][0]
        self.assertEqual(source["status"], "matched")

    def test_one_suffix_candidate_is_only_a_suggestion(self):
        self.source("packages/one/src/index.ts")
        self.report("/old/build/src/index.ts")
        source = self.result(1)["reports"][0]["sources"][0]
        self.assertEqual(source["status"], "unresolved")
        self.assertEqual(len(source["candidates"]), 1)
        self.assertTrue(source["candidates"][0].endswith("packages/one/src/index.ts"))

    def test_multi_component_source_requires_two_suffix_components(self):
        self.source("src/index.ts")
        self.report("different/index.ts")
        source = self.result(1)["reports"][0]["sources"][0]
        self.assertEqual(source["status"], "unresolved")
        self.assertEqual(source["candidates"], [])

    def test_basename_source_can_suggest_a_candidate(self):
        self.source("src/index.ts")
        self.report("index.ts")
        source = self.result(1)["reports"][0]["sources"][0]
        self.assertEqual(source["status"], "unresolved")
        self.assertEqual(len(source["candidates"]), 1)

    def test_untracked_and_deleted_sources_do_not_match(self):
        self.source("src/untracked.ts", tracked=False)
        deleted = self.source("src/deleted.ts")
        deleted.unlink()
        self.report("src/untracked.ts", "src/deleted.ts")
        sources = self.result(1)["reports"][0]["sources"]
        self.assertEqual(len(sources), 2)
        self.assertTrue(all(source["status"] == "unresolved" for source in sources))

    def test_multiple_reports_and_absolute_source(self):
        absolute = self.source("src/한글 file.ts")
        self.source("src/other.ts")
        self.report(str(absolute), name="reports/first.info")
        second = self.report("src/other.ts", name="reports/second.info")
        payload = self.result(0, "--report", "reports/first.info",
                              "--report", str(second), root=self.root)
        self.assertEqual(len(payload["reports"]), 2)
        self.assertTrue(all(report["status"] == "pass" for report in payload["reports"]))

    def test_one_missing_report_fails_the_batch(self):
        self.source("src/index.ts")
        self.report("src/index.ts")
        payload = self.result(1, "--report", "coverage/lcov.info",
                              "--report", "missing.info")
        self.assertEqual([r["status"] for r in payload["reports"]],
                         ["pass", "missing"])

    def test_empty_source_record_is_invalid(self):
        self.report("")
        source = self.result(1)["reports"][0]["sources"][0]
        self.assertEqual(source["status"], "invalid")

    def test_invalid_utf8_report_is_an_error(self):
        report = self.report()
        report.write_bytes(b"SF:src/\xff.ts\n")
        payload = self.result(2)
        self.assertEqual(payload["reports"][0]["status"], "error")

    def test_root_outside_git_is_an_error(self):
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        payload = self.result(2, root=outside)
        self.assertTrue(payload["error"])
        self.assertEqual(list(outside.iterdir()), [])

    def test_bare_repository_is_not_a_worktree(self):
        bare = Path(self.temp.name) / "bare.git"
        self.git("init", "--quiet", "--bare", str(bare))
        payload = self.result(2, root=bare)
        self.assertIn("worktree", payload["error"])

    def test_scan_root_can_be_a_tracked_subdirectory(self):
        self.source("packages/one/src/index.ts")
        self.source("packages/two/src/index.ts")
        self.report("src/index.ts", name="packages/one/coverage/lcov.info")
        scan_root = self.root / "packages/one"
        self.assertEqual(self.result(0, root=scan_root)["reports"][0]["status"], "pass")
        self.report("packages/two/src/index.ts", name="packages/one/coverage/lcov.info")
        entry = self.result(1, root=scan_root)["reports"][0]["sources"][0]
        self.assertEqual(entry["status"], "unresolved")
        self.assertEqual(entry["candidates"], ["src/index.ts"])

    def test_foreign_drive_path_does_not_become_relative(self):
        self.source("src/index.ts")
        self.report("Z:/../src/index.ts")
        entry = self.result(1)["reports"][0]["sources"][0]
        self.assertEqual(entry["status"], "unresolved")
        self.assertEqual(entry["candidates"], ["src/index.ts"])

    def test_missing_root_is_not_created(self):
        missing = Path(self.temp.name) / "absent"
        self.result(2, root=missing)
        self.assertFalse(missing.exists())

    def test_cli_preserves_reports_sources_and_git_index(self):
        source = self.source("src/index.ts")
        report = self.report("src/index.ts")
        index = self.root / ".git" / "index"
        before = {path: path.read_bytes() for path in (source, report, index)}
        self.result(0)
        for path, contents in before.items():
            self.assertEqual(path.read_bytes(), contents, msg=str(path))

    def test_default_table_version_and_usage(self):
        self.source("src/index.ts")
        self.report("src/index.ts")
        table = self.run_cli()
        self.assertEqual(table.returncode, 0, msg=table.stderr)
        self.assertTrue(table.stdout.strip())
        version = self.run_cli("--version")
        self.assertEqual(version.returncode, 0, msg=version.stderr)
        self.assertTrue(version.stdout.strip())
        invalid = self.run_cli("--format", "unsupported")
        self.assertEqual(invalid.returncode, 2)


if __name__ == "__main__":
    unittest.main()
