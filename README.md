# LCOV Preflight

[한국어](README.ko.md)

LCOV Preflight checks whether the source paths in an LCOV report match currently existing, Git-tracked files before you run a coverage scanner. Run the standalone release script locally with Python 3.11 or newer and Git.

## Run

Download `lcov_preflight.py` from the [v0.1.0 release](https://github.com/erossx/lcov-preflight/releases/tag/v0.1.0), then run it from your project.

```sh
python lcov_preflight.py
python lcov_preflight.py --root /path/to/project --report coverage/lcov.info
python lcov_preflight.py --report coverage/unit.info --report coverage/integration.info
python lcov_preflight.py --format json
python lcov_preflight.py --version
```

`--root` defaults to the current directory and may point anywhere inside a Git worktree. `--report` accepts a path relative to that root or an absolute path. Repeat it to check multiple reports. With no `--report`, the tool checks `coverage/lcov.info`. `--format` accepts `table` or `json` and defaults to `table`.

## What the check means

An LCOV `SF` entry passes when its path exactly identifies an existing, tracked file beneath the selected root. A local absolute path can also pass when it identifies such a file beneath that root. Files elsewhere in the worktree are outside the check when you select a narrower root.

Missing reports, empty or invalid `SF` entries, unresolved paths, and paths with ambiguous suffix candidates fail the check. Suffix matches appear as diagnostic suggestions. Only an exact path can pass. The check reads the reports and checkout files.

This is an early check before the scanner runs. Use the same working directory, generated coverage artifacts, and report paths that you configure for your scanner. A pass confirms that the specified paths resolve against the local checkout.

Use the scanner's own output to confirm report ingestion, coverage percentages and the effect of scanner settings such as exclusions.

## GitHub Actions

Place this step after checkout, Python setup, and coverage generation. Make the downloaded release script available in the workspace first. Adjust the root and report path to match your scanner configuration.

```yaml
- name: Check LCOV source paths
  run: python lcov_preflight.py --root . --report coverage/lcov.info
```

The command returns a nonzero exit code on findings or execution errors so the workflow can stop before scanning.

## Output and exit codes

Table output is intended for reading in a terminal. JSON output has top-level `schema_version` set to `1`, `status`, and `reports`. Each report contains `path`, `status`, `detail`, and `sources`. Each source contains `line`, `path`, `status`, and `candidates`. An unusable scan root produces a top-level `error`.

| Exit code | Meaning |
| --- | --- |
| `0` | Every checked source path is an exact match |
| `1` | Coverage input findings |
| `2` | Usage, scan-root, or I/O errors |

## Development

Run the test suite from the repository root.

```sh
python -m unittest discover -s tests -v
python scripts/test_generated_lcov.py  # requires Node.js 24 or newer
```
