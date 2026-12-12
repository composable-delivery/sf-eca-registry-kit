#!/usr/bin/env python3
"""Decides whether a maintainer's review run may check, and deploy, one pull request commit (stdlib only).

    python3 scripts/review_gate.py --pull pull.json --reviews reviews.json \
        --maintainers maintainers.yaml --repository owner/name --default-branch main \
        --ref refs/heads/main --sha <head sha> --actor-id <id> [--deploy] --output "$GITHUB_OUTPUT"

--pull is the pull request as the REST API returns it and --reviews its reviews (a list, or the
pages `gh api --paginate --slurp` writes). Refused unless the run is on the default branch (--ref), the pull request is open, its head is
exactly --sha, the actor is a maintainer, and a fork's pull request targets the default branch.
With --deploy a maintainer must also have approved exactly --sha (and requested no changes), or
a maintainer opened the pull request. On success it appends base_sha and author_id to --output.

Exit status: 0 allowed, 1 refused (each reason on stderr), 2 unusable input.
"""
import argparse
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import pr_scope  # noqa: E402

SHA = re.compile(r"^[0-9a-f]{40}$")
REPO = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
LIMIT = 8 * 1024 * 1024
DECISIVE = {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}


def load_json(path):
    try:
        file = pathlib.Path(path)
        if file.stat().st_size > LIMIT:
            raise pr_scope.InputError(f"{path} is larger than {LIMIT} bytes")
        return json.loads(file.read_text())
    except (OSError, ValueError) as err:
        raise pr_scope.InputError(f"cannot read {path}: {err}")


def flatten_reviews(data):
    """Accepts a flat list of reviews or a list of pages of reviews."""
    if not isinstance(data, list):
        raise pr_scope.InputError("reviews must be a list")
    reviews = []
    for item in data:
        if isinstance(item, list):
            reviews.extend(item)
        else:
            reviews.append(item)
    return reviews


def maintainers_from(path):
    try:
        found = pr_scope.yaml_int_list(pathlib.Path(path).read_text(), "maintainers")
    except OSError as err:
        raise pr_scope.InputError(f"cannot read {path}: {err}")
    if not found:
        raise pr_scope.InputError(f"{path} lists no maintainers in the canonical shape")
    return found


def dig(data, *keys):
    for key in keys:
        if not isinstance(data, dict) or key not in data:
            raise pr_scope.InputError(f"the pull request has no {'.'.join(keys)}")
        data = data[key]
    return data


def facts_of(pull):
    """Reads and validates the fields the decision uses."""
    facts = {"state": dig(pull, "state"), "base_ref": dig(pull, "base", "ref")}
    for name, keys in (("base_sha", ("base", "sha")), ("head_sha", ("head", "sha"))):
        value = dig(pull, *keys)
        if not isinstance(value, str) or not SHA.match(value):
            raise pr_scope.InputError(f"the pull request's {'.'.join(keys)} is not a commit SHA")
        facts[name] = value
    for name in ("state", "base_ref"):
        if not isinstance(facts[name], str):
            raise pr_scope.InputError(f"the pull request's {name} is not text")
    repo = dig(pull, "head").get("repo")
    head_repo = repo.get("full_name") if isinstance(repo, dict) else None
    if head_repo is not None and not isinstance(head_repo, str):
        raise pr_scope.InputError("the pull request's head.repo.full_name is not text")
    facts["head_repo"] = head_repo
    for name, value in (("author_id", dig(pull, "user", "id")), ("number", dig(pull, "number"))):
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise pr_scope.InputError(f"the pull request's {name} is not a positive integer")
        facts[name] = value
    return facts


def approved_at(reviews, sha, maintainers):
    """True when a maintainer approved exactly sha and no maintainer's latest review requests changes."""
    latest = {}
    for review in reviews:
        user = review.get("user") if isinstance(review, dict) else None
        user_id = user.get("id") if isinstance(user, dict) else None
        if isinstance(user_id, int) and review.get("state") in DECISIVE:
            latest[user_id] = review
    if any(latest.get(m, {}).get("state") == "CHANGES_REQUESTED" for m in maintainers):
        return False
    return any(
        latest.get(m, {}).get("state") == "APPROVED" and latest[m].get("commit_id") == sha
        for m in maintainers
    )


def decide(pull, reviews, maintainers, repository, default_branch, ref, sha, actor_id, deploy):
    """Returns (facts, reasons); no reasons means allowed."""
    if not SHA.match(sha):
        raise pr_scope.InputError("--sha must be 40 lowercase hex characters")
    facts = facts_of(pull)
    reasons = []
    if facts["state"] != "open":
        reasons.append("the pull request is not open")
    if facts["head_sha"] != sha:
        reasons.append(f"the pull request's head is {facts['head_sha']}, not {sha}")
    if actor_id not in maintainers:
        reasons.append("only a maintainer runs a review")
    if ref != f"refs/heads/{default_branch}":
        reasons.append(f"run the review from {pr_scope.shown(default_branch)}")
    if facts["head_repo"] != repository and facts["base_ref"] != default_branch:
        reasons.append(f"a pull request from a fork is checked only against {pr_scope.shown(default_branch)}")
    if deploy and not (
        approved_at(reviews, sha, maintainers) or facts["author_id"] in maintainers
    ):
        reasons.append(f"no maintainer approved {sha}; approve that commit, then run again")
    return facts, reasons


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("pull", "reviews", "maintainers", "repository", "default-branch", "ref", "sha", "output"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--actor-id", type=int, required=True)
    parser.add_argument("--deploy", action="store_true")
    args = parser.parse_args(argv)
    try:
        if not REPO.match(args.repository):
            raise pr_scope.InputError("--repository must be owner/name")
        facts, reasons = decide(
            load_json(args.pull), flatten_reviews(load_json(args.reviews)), maintainers_from(args.maintainers),
            args.repository, args.default_branch, args.ref, args.sha, args.actor_id, args.deploy,
        )
    except pr_scope.InputError as err:
        print(f"review_gate: {err}", file=sys.stderr)
        return 2
    if reasons:
        for reason in reasons:
            print(f"refused: {reason}", file=sys.stderr)
        return 1
    with open(args.output, "a") as out:
        out.write(f"base_sha={facts['base_sha']}\nauthor_id={facts['author_id']}\n")
    print(f"allowed: pull request {facts['number']} at {args.sha}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
