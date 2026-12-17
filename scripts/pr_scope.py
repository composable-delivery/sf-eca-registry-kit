#!/usr/bin/env python3
"""Checks who a registry pull request may change (stdlib only).

    python3 scripts/pr_scope.py --event event.json --base base/ --head pr/ [--head-sha SHA]

--event is the pull_request event JSON GitHub sends; only pull_request.user.id is read, because
GitHub authenticates it and a commit's author fields are free text. --base is a checkout of the
base branch and --head a checkout of the pull request's head, read as data: nothing in it is run.
The records that decide who may submit are read from --base, never from --head.

Rules, in the order of the plugin's `sf eca template registry check --pr-event`:
  * every tracked path counts, read with `git ls-tree` from each checkout's HEAD; nothing is skipped
    by folder name;
  * a link, a gitlink (submodule), an entry of any other mode and a file name with a control
    character or that is not UTF-8 are refused for everyone;
  * a mode change is a change;
  * a pull request that changes a templates/<login>/.publisher.yaml or maintainers.yaml is for
    the registry's maintainers (numeric ids in the base's maintainers.yaml) and changes nothing
    else;
  * any other pull request changes paths under templates/<login>/ of exactly one login: each
    template's folder holds its template.yaml, tests and README.md (a maintainer may also change
    other paths); a submitter never changes templates/<login>/.publisher.yaml;
  * that login's folder exists in the base, and the author's id is its account id or one of its
    submitters.
--head-sha, when given, must be the 40-hex commit the head checkout is at.
Every path in a message is escaped by shown(), so a file name cannot write a workflow command.
The YAML records are read only in the canonical shape `sf eca` writes (a flow list on one line or a
block list); a record in any other shape is not trusted, so the pull request is refused.

Exit status: 0 allowed, 1 refused (each reason on stderr), 2 unusable input.
"""
import argparse
import json
import os
import pathlib
import re
import subprocess
import sys

CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
REGULAR = {"100644", "100755"}
LINK = "120000"
GITLINK = "160000"
SHA = re.compile(r"^[0-9a-f]{40}$")
PUBLISHER_FILE = ".publisher.yaml"
MAINTAINERS_FILE = "maintainers.yaml"
OWNED = re.compile(r"^templates/([^/]+)/")
RECORD = re.compile(r"^templates/[^/]+/\.publisher\.yaml$")
LOGIN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,37}[a-z0-9])?$")


class InputError(Exception):
    pass


def read_event(path):
    try:
        event = json.loads(pathlib.Path(path).read_text())
        user_id = event["pull_request"]["user"]["id"]
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise InputError(f"cannot read the pull request author from {path}: {err}")
    if not isinstance(user_id, int) or isinstance(user_id, bool) or user_id <= 0:
        raise InputError("pull_request.user.id must be a positive integer")
    return user_id


def shown(path):
    """Escapes control characters (C0, DEL, C1), backslashes and lone surrogates as \\xNN (code point in hex)."""
    return "".join(
        f"\\x{ord(c):02x}" if ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F or c == "\\" or 0xD800 <= ord(c) <= 0xDFFF else c
        for c in path
    )


def git(root, *args):
    """Runs git in a checkout; the search for a repository stops at the checkout's parent."""
    root = pathlib.Path(root)
    env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(root.resolve().parent)}
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, env=env)
    except OSError as err:
        raise InputError(f"{root} is not a git checkout: {err}")
    if done.returncode != 0:
        raise InputError(f"{root} is not a git checkout: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout


def tree(root):
    """Returns ({path: (mode, oid)}, [paths that are not UTF-8 or hold a control character]) of HEAD."""
    entries, bad = {}, []
    for record in git(root, "ls-tree", "-r", "-z", "--full-tree", "HEAD").split(b"\0"):
        if not record:
            continue
        meta, tab, raw = record.partition(b"\t")
        fields = meta.decode("ascii", "replace").split(" ")
        if not tab or len(fields) != 3 or not raw:
            raise InputError(f"{root}: git ls-tree printed an entry that is not <mode> <type> <oid><tab><path>")
        mode, _, oid = fields
        try:
            path = raw.decode("utf-8")
        except UnicodeDecodeError:
            bad.append(raw.decode("utf-8", "surrogateescape"))
            continue
        if CONTROL.search(path):
            bad.append(path)
        entries[path] = (mode, oid)
    return entries, bad


def head_commit(root):
    return git(root, "rev-parse", "HEAD").decode("ascii", "replace").strip()


def int_list(text):
    """Parses `[1, 2]` into ints; None when it is not exactly that."""
    inner = text.strip()
    if not (inner.startswith("[") and inner.endswith("]")):
        return None
    body = inner[1:-1].strip()
    if body == "":
        return []
    items = [item.strip() for item in body.split(",")]
    if not all(re.fullmatch(r"[1-9][0-9]*", item) for item in items):
        return None
    return [int(item) for item in items]


def yaml_int_list(text, key):
    """Reads `key: [..]` or `key:` followed by `- n` lines; None when the shape is not canonical."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        match = re.fullmatch(rf"{key}:\s*(.*?)\s*(#.*)?", line)
        if not match:
            continue
        value = match.group(1)
        if value:
            return int_list(value)
        items = []
        for follow in lines[index + 1:]:
            block = re.fullmatch(r"\s*-\s+([1-9][0-9]*)\s*(#.*)?", follow)
            if not block:
                break
            items.append(int(block.group(1)))
        return items
    return None


def maintainers_of(base):
    path = pathlib.Path(base) / MAINTAINERS_FILE
    try:
        found = yaml_int_list(path.read_text(), "maintainers")
    except OSError:
        return []
    return found or []


def publisher_of(base, login):
    """Returns (account_id, submitters) from the base's record of `login`, or None."""
    path = pathlib.Path(base) / "templates" / login / PUBLISHER_FILE
    try:
        text = path.read_text()
    except OSError:
        return None
    account = re.search(r"^\s+id:\s*([1-9][0-9]*)\s*(#.*)?$", text, re.M)
    submitters = yaml_int_list(text, "submitters")
    if not account or submitters is None:
        return None
    return int(account.group(1)), submitters


def refusals_of(entries, bad, suffix):
    reasons = [
        f"{shown(path)}: a file name with a control character or that is not UTF-8 is not allowed{suffix}"
        for path in bad
    ]
    for path, (mode, _) in entries.items():
        if mode == LINK:
            reasons.append(f"{shown(path)}: a link is not allowed{suffix}")
        elif mode == GITLINK:
            reasons.append(f"{shown(path)}: a submodule (gitlink) is not allowed{suffix}")
        elif mode not in REGULAR:
            reasons.append(f"{shown(path)}: an entry of mode {mode} is not allowed{suffix}")
    return reasons


def check(author, base, head):
    """Returns the list of reasons the pull request is refused; empty when it is allowed."""
    base_tree, base_bad = tree(base)
    head_tree, head_bad = tree(head)
    reasons = refusals_of(head_tree, head_bad, "") + refusals_of(base_tree, base_bad, " (base)")
    changed = sorted(p for p in set(base_tree) | set(head_tree) if base_tree.get(p) != head_tree.get(p))
    if not changed:
        return reasons
    maintainer = author in maintainers_of(base)
    records = [p for p in changed if RECORD.match(p)]
    touches_maintainers = MAINTAINERS_FILE in changed
    if records or touches_maintainers:
        if not maintainer:
            for path in records + ([MAINTAINERS_FILE] if touches_maintainers else []):
                reasons.append(f"{shown(path)}: only the registry's maintainers change this file")
        others = [p for p in changed if not RECORD.match(p) and p != MAINTAINERS_FILE]
        if others or (records and touches_maintainers):
            reasons.append(
                f"a pull request that changes {PUBLISHER_FILE} or {MAINTAINERS_FILE} changes nothing else"
            )
        return reasons
    logins = set()
    for path in changed:
        match = OWNED.match(path)
        if match:
            logins.add(match.group(1))
        elif not maintainer:
            reasons.append(
                f"{shown(path)}: a publisher's pull request changes only files under templates/<its login>/"
            )
    if len(logins) > 1:
        reasons.append(f"a pull request changes one publisher folder, not {shown(', '.join(sorted(logins)))}")
    for login in sorted(logins):
        if not LOGIN.match(login):
            reasons.append(f"templates/{shown(login)}/: not a publisher folder name")
            continue
        record = publisher_of(base, login)
        if record is None:
            reasons.append(f"templates/{shown(login)}/: not a publisher of this registry; a maintainer adds the folder first")
            continue
        account_id, submitters = record
        if author != account_id and author not in submitters:
            reasons.append(f"templates/{shown(login)}/: user {author} is not a submitter of {shown(login)}")
    return reasons


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--event", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--head-sha")
    args = parser.parse_args(argv)
    try:
        author = read_event(args.event)
        for directory in (args.base, args.head):
            if not pathlib.Path(directory).is_dir():
                raise InputError(f"{directory} is not a directory")
        if args.head_sha is not None:
            if not SHA.match(args.head_sha):
                raise InputError("--head-sha must be 40 lowercase hex characters")
            if head_commit(args.head) != args.head_sha:
                raise InputError(f"{args.head} is at {head_commit(args.head)}, not {args.head_sha}")
        reasons = check(author, args.base, args.head)
    except InputError as err:
        print(f"pr_scope: {err}", file=sys.stderr)
        return 2
    if reasons:
        for reason in reasons:
            print(f"refused: {reason}", file=sys.stderr)
        return 1
    print(f"allowed: user {author}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
