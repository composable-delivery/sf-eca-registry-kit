#!/usr/bin/env python3
"""Computes the least version a registry release may carry (stdlib only).

    python3 scripts/compute_bump.py --current dist/index.json --tag v0.3.0 \\
        [--previous previous/index.json --previous-version 0.2.3]

A removed template or a changed index schema is a major bump, an added template a minor bump, a
changed template (a different sha256) a patch bump; a release with no change still needs a higher
version, so it is a patch bump. The tag must be at least that minimum. Without --previous this is
the first release and any version from 0.0.1 up is accepted.

Prints {"level", "minimum", "tag"} as JSON. Exit status: 0 the tag is high enough, 1 it is lower,
2 unusable input.
"""
import argparse
import json
import pathlib
import re
import sys

VERSION = re.compile(r"^v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")


class InputError(Exception):
    pass


def parse_version(text):
    match = VERSION.match(text)
    if not match:
        raise InputError(f"{text!r} is not MAJOR.MINOR.PATCH")
    return tuple(int(part) for part in match.groups())


def load_index(path):
    try:
        index = json.loads(pathlib.Path(path).read_text())
        entries = {(t["publisher"], t["id"]): t["sha256"] for t in index["templates"]}
        return index["schema"], entries
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise InputError(f"cannot read the index {path}: {err}")


def level_of(previous, current):
    """Returns "major", "minor" or "patch" for the change from `previous` to `current`."""
    prev_schema, prev = previous
    cur_schema, cur = current
    if prev_schema != cur_schema or set(prev) - set(cur):
        return "major"
    if set(cur) - set(prev):
        return "minor"
    return "patch"


def bump(version, level):
    major, minor, patch = version
    if level == "major":
        return (major + 1, 0, 0)
    if level == "minor":
        return (major, minor + 1, 0)
    return (major, minor, patch + 1)


def fmt(version):
    return ".".join(str(part) for part in version)


def compute(previous_index, previous_version, current_index, tag):
    tag_version = parse_version(tag)
    if previous_index is None:
        minimum = (0, 0, 1)
        level = "first"
    else:
        level = level_of(previous_index, current_index)
        minimum = bump(parse_version(previous_version), level)
    return {"level": level, "minimum": fmt(minimum), "tag": fmt(tag_version)}, tag_version >= minimum


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--current", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--previous")
    parser.add_argument("--previous-version")
    args = parser.parse_args(argv)
    try:
        if bool(args.previous) != bool(args.previous_version):
            raise InputError("--previous and --previous-version go together")
        previous = load_index(args.previous) if args.previous else None
        result, ok = compute(previous, args.previous_version, load_index(args.current), args.tag)
    except InputError as err:
        print(f"compute_bump: {err}", file=sys.stderr)
        return 2
    print(json.dumps(result))
    if not ok:
        print(
            f"compute_bump: the tag {args.tag} is lower than the least version for this change, {result['minimum']}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
