#!/usr/bin/env python3
"""Check that LCOV source paths resolve in a Git checkout before upload."""

import argparse
from collections import defaultdict
import json
import ntpath
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import posixpath
import subprocess
import sys

VERSION = "0.1.0"
SCHEMA_VERSION = 1


class CheckoutError(Exception):
    """The scan root could not be inspected."""


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    parser.add_argument(
        "--root", type=Path, default=Path("."), metavar="DIR",
        help="scan directory inside the Git checkout (default: current directory)",
    )
    parser.add_argument(
        "--report", type=Path, action="append", metavar="FILE",
        help="report path relative to the scan root or absolute (default: coverage/lcov.info)",
    )
    parser.add_argument("--format", choices=("table", "json"), default="table")
    return parser.parse_args(argv)


def checkout_files(root):
    command = ["git", "-C", str(root)]
    worktree = subprocess.run(
        [*command, "rev-parse", "--is-inside-work-tree"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
    )
    if worktree.returncode != 0 or worktree.stdout.strip() != b"true":
        raise CheckoutError(f"scan root is not inside a Git worktree: {root}")

    result = subprocess.run(
        [*command, "ls-files", "--cached", "-z", "--", "."],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.decode(errors="replace").strip()
        raise CheckoutError(f"cannot list Git-tracked files in {root}: {detail}")

    files = set()
    for name in result.stdout.split(b"\0"):
        if not name:
            continue
        relative = os.fsdecode(name)
        path = root / relative
        if path.is_file() and path.resolve().is_relative_to(root):
            files.add(relative)
    return files


def suffix_index(files):
    by_name = defaultdict(list)
    for path in sorted(files):
        parts = PurePosixPath(path).parts
        by_name[parts[-1]].append(parts)
    return by_name


def candidate_paths(source, by_name):
    parts = PurePosixPath(source).parts
    if not parts:
        return []
    # A shared filename alone is weak evidence if the report also gave a directory.
    best_length = min(2, len(parts))
    matches = []
    for candidate in by_name.get(parts[-1], ()):
        length = 0
        for source_part, candidate_part in zip(reversed(parts), reversed(candidate)):
            if source_part != candidate_part:
                break
            length += 1
        if length > best_length:
            best_length = length
            matches.clear()
        if length == best_length:
            matches.append("/".join(candidate))
    return matches


def checkout_relative(source, roots):
    native = Path(source)
    if native.is_absolute():
        # Do not resolve or open absolute paths mentioned by the report.
        absolute = Path(os.path.abspath(native))
        for root in roots:
            if absolute.is_relative_to(root):
                return absolute.relative_to(root).as_posix()
        return None
    if PureWindowsPath(source).drive or source.startswith("/"):
        return None
    if source == ".." or source.startswith("../"):
        return None
    return source


def check_source(path, line, roots, files, by_name):
    record = {"line": line, "path": path, "status": "invalid", "candidates": []}
    if not path or "\0" in path:
        return record
    portable_path = path.replace("\\", "/")
    windows_path = PureWindowsPath(portable_path)
    if windows_path.drive:
        if not windows_path.root:
            return record
        source = ntpath.normpath(portable_path).replace("\\", "/")
    else:
        source = posixpath.normpath(portable_path)

    relative = checkout_relative(source, roots)
    if relative in files:
        record["status"] = "matched"
        return record
    record["candidates"] = candidate_paths(source, by_name)
    record["status"] = "ambiguous" if len(record["candidates"]) > 1 else "unresolved"
    return record


def check_report(report, roots, files, by_name):
    result = {"path": str(report), "status": "pass", "detail": None, "sources": []}
    path = roots[0] / report
    try:
        with path.open(encoding="utf-8-sig") as stream:
            seen = set()
            for line_number, line in enumerate(stream, start=1):
                if not line.startswith("SF:"):
                    continue
                source = line[3:].rstrip("\r\n")
                if source in seen:
                    continue
                seen.add(source)
                entry = check_source(source, line_number, roots, files, by_name)
                result["sources"].append(entry)
    except FileNotFoundError:
        result.update(status="missing", detail="coverage report does not exist")
    except (OSError, UnicodeError) as error:
        result.update(status="error", detail=str(error), sources=[])
    else:
        if not result["sources"]:
            result.update(status="empty", detail="no LCOV SF: source records found")
        elif any(entry["status"] != "matched" for entry in result["sources"]):
            result.update(status="fail")
    return result


def check(root, reports):
    display_root = Path(os.path.abspath(root))
    if not display_root.is_dir():
        raise CheckoutError(f"scan root is not a directory: {display_root}")
    canonical_root = display_root.resolve()
    roots = (display_root, canonical_root)
    files = checkout_files(canonical_root)
    by_name = suffix_index(files)
    return [check_report(report, roots, files, by_name) for report in reports]


def quoted(value):
    return json.dumps(value, ensure_ascii=True)


def print_table(results):
    for report in results:
        path = quoted(report["path"])
        print(f"{report['status'].upper():<7} {path}")
        if report["detail"]:
            print(f"        {quoted(report['detail'])}")
        for source in report["sources"]:
            if source["status"] == "matched":
                continue
            print(f"        line {source['line']}: {source['status']} {quoted(source['path'])}")
            for candidate in source["candidates"]:
                print(f"          candidate {quoted(candidate)}")
        count = sum(source["status"] == "matched" for source in report["sources"])
        if report["sources"]:
            print(f"        {count}/{len(report['sources'])} distinct source paths matched")


def main(argv=None):
    args = arguments(argv)
    report = {"schema_version": SCHEMA_VERSION, "status": "error", "reports": []}
    try:
        report["reports"] = check(args.root, args.report or [Path("coverage/lcov.info")])
    except (OSError, CheckoutError) as error:
        report["error"] = str(error)
    else:
        states = {result["status"] for result in report["reports"]}
        if "error" not in states:
            report["status"] = "pass" if states == {"pass"} else "fail"

    if args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=True))
    elif "error" in report:
        print(f"lcov-preflight: {quoted(report['error'])}", file=sys.stderr)
    else:
        print_table(report["reports"])
    return {"pass": 0, "fail": 1, "error": 2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
