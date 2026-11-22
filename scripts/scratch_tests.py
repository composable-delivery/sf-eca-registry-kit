#!/usr/bin/env python3
"""Deploys each test of a registry to a scratch org and compares what the org holds (stdlib only).

    python3 scripts/scratch_tests.py --registry pr --org my-scratch [--sf sf]

For every templates/<login>/<id>/tests/<test>/expected/ it deploys the Metadata API package with
`sf project deploy start --metadata-dir`, retrieves the same members with
`sf project retrieve start --manifest`, and compares every file of expected/ with the retrieved
one after normalizing whitespace between XML elements. A difference, a deploy failure or a missing
retrieved file fails the run. Run only against a scratch org, from the workflow's approved run.
Not exercised against a real org yet: the first approved run decides whether the org adds elements
that need ignoring.

Exit status: 0 every test matches, 1 a test failed, 2 unusable input.
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import tempfile

IGNORED_TOP = {"package.xml"}


def normalize(text):
    """Collapses whitespace between XML elements, so layout differences are not differences."""
    return re.sub(r">\s+<", "><", text.strip())


def tests(registry):
    root = pathlib.Path(registry) / "templates"
    return sorted(p.parent.parent for p in root.glob("*/*/tests/*/expected/package.xml"))


def sf_json(sf, args, run=subprocess.run):
    result = run([sf, *args, "--json"], capture_output=True, text=True)
    try:
        body = json.loads(result.stdout or "{}")
    except ValueError:
        body = {}
    return result.returncode, body, result.stderr


def compare(expected_dir, retrieved_dir):
    """Returns the list of differences between expected/ and a retrieved package."""
    problems = []
    for path in sorted(p for p in expected_dir.rglob("*") if p.is_file()):
        rel = path.relative_to(expected_dir).as_posix()
        if rel in IGNORED_TOP:
            continue
        other = retrieved_dir / rel
        if not other.is_file():
            problems.append(f"{rel}: the org returned no such file")
        elif normalize(path.read_text()) != normalize(other.read_text()):
            problems.append(f"{rel}: differs from what the org holds")
    return problems


def run_test(sf, org, test_dir, run=subprocess.run):
    expected = test_dir / "expected"
    code, body, err = sf_json(sf, ["project", "deploy", "start", "--metadata-dir", str(expected), "--target-org", org, "--wait", "30"], run)
    if code != 0:
        return [f"deploy failed: {body.get('message') or err.strip() or code}"]
    with tempfile.TemporaryDirectory() as out:
        code, body, err = sf_json(
            sf,
            ["project", "retrieve", "start", "--manifest", str(expected / "package.xml"), "--target-metadata-dir", out, "--unzip", "--target-org", org, "--wait", "30"],
            run,
        )
        if code != 0:
            return [f"retrieve failed: {body.get('message') or err.strip() or code}"]
        retrieved = next((p for p in pathlib.Path(out).iterdir() if p.is_dir()), pathlib.Path(out))
        return compare(expected, retrieved)


def main(argv=None, run=subprocess.run):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--registry", required=True)
    parser.add_argument("--org", required=True)
    parser.add_argument("--sf", default="sf")
    args = parser.parse_args(argv)
    found = tests(args.registry)
    if not found:
        print("scratch_cases: no tests found", file=sys.stderr)
        return 2
    failed = 0
    for test_dir in found:
        name = test_dir.relative_to(pathlib.Path(args.registry) / "templates").as_posix()
        problems = run_test(args.sf, args.org, test_dir, run)
        if problems:
            failed += 1
            for problem in problems:
                print(f"FAIL {name}: {problem}", file=sys.stderr)
        else:
            print(f"ok   {name}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
