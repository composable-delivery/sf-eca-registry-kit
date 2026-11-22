#!/usr/bin/env python3
"""Verifies a registry bundle tarball against its lock and its GitHub attestation (stdlib only).

    python3 scripts/attest_verify.py --tarball bundle.tgz --sha512 <hex> --repo owner/repo

The sha512 is the one in the plugin's bundle.lock.json and is checked first; then
`gh attestation verify <tarball> --repo <repo>` must succeed, which checks the build provenance
GitHub signed for that exact file. `--gh` names another `gh` executable.

Exit status: 0 verified, 1 refused, 2 unusable input.
"""
import argparse
import hashlib
import pathlib
import re
import subprocess
import sys


def main(argv=None, run=subprocess.run):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tarball", required=True)
    parser.add_argument("--sha512", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--gh", default="gh")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[0-9a-f]{128}", args.sha512):
        print("attest_verify: --sha512 must be 128 lowercase hex characters", file=sys.stderr)
        return 2
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", args.repo):
        print("attest_verify: --repo must be owner/repo", file=sys.stderr)
        return 2
    try:
        data = pathlib.Path(args.tarball).read_bytes()
    except OSError as err:
        print(f"attest_verify: cannot read {args.tarball}: {err}", file=sys.stderr)
        return 2
    if hashlib.sha512(data).hexdigest() != args.sha512:
        print("attest_verify: the tarball does not match the sha512", file=sys.stderr)
        return 1
    try:
        result = run([args.gh, "attestation", "verify", args.tarball, "--repo", args.repo], capture_output=True, text=True)
    except OSError as err:
        print(f"attest_verify: cannot run {args.gh}: {err}", file=sys.stderr)
        return 2
    if result.returncode != 0:
        print(f"attest_verify: no valid attestation for {args.tarball} from {args.repo}", file=sys.stderr)
        sys.stderr.write(result.stderr or "")
        return 1
    print(f"verified {args.tarball} ({args.repo})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
