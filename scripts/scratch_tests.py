#!/usr/bin/env python3
"""Deploys each test of a registry to a scratch org and compares what the org holds (stdlib only).

    python3 scripts/scratch_tests.py --registry pr --org my-scratch [--username admin@scratch] [--sf sf]

For every templates/<login>/<id>/tests/<test>/expected/sfdx-project.json it validates the file's
keys and values, copies the one package directory it lists into a fresh project with an
sfdx-project.json the kit writes (packageDirectories, sourceApiVersion and the replacements under
that directory), and deploys it with `sf project deploy start --source-dir`. It then generates a
manifest, retrieves the same members into a second fresh project and compares every file of
expected/ with the retrieved one after normalizing whitespace between XML elements.
A replacement `${ECA_..._USER__X}` in expected/ is set to the scratch org's admin username, and that username is substituted before the comparison. A key,
pattern or entry that the validation does not name is refused before anything is deployed.
Run only against a scratch org, from the workflow's approved run. Whether the org's prerun hook
accepts the admin as run-as user is decided by the org.

Exit status: 0 every test matches, 1 a test failed, 2 unusable input.
"""
import argparse
import json
import os
import pathlib
import re
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from pr_scope import shown  # noqa: E402

PKG_PATH = re.compile(r"^[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$")
FILE_PATH = re.compile(r"^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*$")
API = re.compile(r"^[0-9]{2,3}\.0$")
ENV = re.compile(r"^ECA_[A-Z_]+_USER__[A-Z0-9_]+$")
PROJECT_KEYS = {"packageDirectories", "sourceApiVersion", "replacements"}
DIRECTORY_KEYS = {"path", "default"}
REPLACEMENT_KEYS = {"filename", "stringToReplace", "replaceWithEnv"}
PROJECT_LIMIT = 64 * 1024


class TestError(Exception):
    pass


def normalize(text):
    """Collapses whitespace between XML elements, so layout differences are not differences."""
    return re.sub(r">\s+<", "><", text.strip())


def tests(registry):
    root = pathlib.Path(registry) / "templates"
    return sorted(p.parent.parent for p in root.glob("*/*/tests/*/expected/sfdx-project.json"))


def sf_json(sf, args, run=subprocess.run, cwd=None, env=None):
    result = run([sf, *args, "--json"], capture_output=True, text=True, cwd=cwd, env=env)
    try:
        body = json.loads(result.stdout or "{}")
    except ValueError:
        body = {}
    return result.returncode, body, result.stderr


def project_of(expected):
    """Returns the validated contents of expected/sfdx-project.json."""
    path = pathlib.Path(expected) / "sfdx-project.json"
    try:
        if path.is_symlink() or path.stat().st_size > PROJECT_LIMIT:
            raise TestError("sfdx-project.json: a link or a file over 64 KiB is not allowed")
        data = json.loads(path.read_text())
    except (OSError, ValueError) as err:
        raise TestError(f"sfdx-project.json: cannot be read: {err}")
    if not isinstance(data, dict):
        raise TestError("sfdx-project.json: must be an object")
    for key in data:
        if key not in PROJECT_KEYS:
            raise TestError(f"sfdx-project.json: {shown(str(key))} is not allowed")
    directories = data.get("packageDirectories")
    if not isinstance(directories, list) or not directories:
        raise TestError("sfdx-project.json: packageDirectories must be a list")
    listed = []
    for item in directories:
        if not isinstance(item, dict) or not set(item) <= DIRECTORY_KEYS or not isinstance(item.get("path"), str):
            raise TestError("sfdx-project.json: a package directory has only path and default")
        if not PKG_PATH.match(item["path"]):
            raise TestError(f"sfdx-project.json: package directory {shown(item['path'])} is not allowed")
        listed.append(item["path"])
    version = data.get("sourceApiVersion")
    if not isinstance(version, str) or not API.match(version):
        raise TestError("sfdx-project.json: sourceApiVersion must look like 68.0")
    replacements = data.get("replacements", [])
    if not isinstance(replacements, list):
        raise TestError("sfdx-project.json: replacements must be a list")
    for item in replacements:
        if not isinstance(item, dict) or set(item) != REPLACEMENT_KEYS or not all(isinstance(v, str) for v in item.values()):
            raise TestError("sfdx-project.json: a replacement has exactly filename, stringToReplace and replaceWithEnv")
        env, name = item["replaceWithEnv"], item["filename"]
        if not ENV.match(env) or item["stringToReplace"] != "${" + env + "}":
            raise TestError(f"sfdx-project.json: replacement {shown(env)} is not allowed")
        if not FILE_PATH.match(name) or ".." in name.split("/") or not any(name.startswith(d + "/") for d in listed):
            raise TestError(f"sfdx-project.json: replacement file {shown(name)} is not allowed")
    return {"directories": listed, "sourceApiVersion": version, "replacements": replacements}


def real_directory(root, rel):
    """True when root/rel is a directory, False when absent; a link on the way raises TestError."""
    current = pathlib.Path(root)
    for part in rel.split("/"):
        current = current / part
        try:
            mode = os.lstat(current).st_mode
        except FileNotFoundError:
            return False
        if stat.S_ISLNK(mode):
            raise TestError(f"{shown(rel)}: a link or special file is not allowed")
        if not stat.S_ISDIR(mode):
            return False
    return True


def project_file(directory, project):
    own = [r for r in project["replacements"] if r["filename"].startswith(directory + "/")]
    return json.dumps(
        {
            "packageDirectories": [{"path": directory, "default": True}],
            "sourceApiVersion": project["sourceApiVersion"],
            "replacements": own,
        },
        indent=2,
    )


def stage(expected, project, work):
    """Copies the one package directory into work/project with a kit-written sfdx-project.json."""
    present = [d for d in project["directories"] if real_directory(expected, d)]
    if len(present) != 1:
        raise TestError("exactly one package directory with files is supported")
    directory = present[0]
    root = pathlib.Path(work) / "project"
    source = pathlib.Path(expected) / directory
    for here, dirs, files in os.walk(source, followlinks=False):
        here = pathlib.Path(here)
        rel_here = here.relative_to(source)
        for name in dirs + files:
            mode = os.lstat(here / name).st_mode
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise TestError(f"{shown((rel_here / name).as_posix())}: a link or special file is not allowed")
        target = root / directory / rel_here
        target.mkdir(parents=True, exist_ok=True)
        for name in files:
            (target / name).write_bytes((here / name).read_bytes())
    (root / "sfdx-project.json").write_text(project_file(directory, project))
    return root, directory


def org_username(sf, org, run=subprocess.run):
    """Returns the scratch org's username; the response holds an access token and is never printed."""
    code, body, _ = sf_json(sf, ["org", "display", "--target-org", org], run)
    username = (body.get("result") or {}).get("username") if code == 0 else None
    if not isinstance(username, str) or not username:
        raise TestError("could not read the scratch org's username")
    return username


def compare(expected_dir, retrieved_dir, substitutions=None):
    """Returns the list of differences between expected/ and a retrieved package."""
    problems = []
    for path in sorted(p for p in expected_dir.rglob("*") if p.is_file()):
        rel = path.relative_to(expected_dir).as_posix()
        other = retrieved_dir / rel
        if not other.is_file():
            problems.append(f"{shown(rel)}: the org returned no such file")
            continue
        want, got = path.read_bytes(), other.read_bytes()
        try:
            text = want.decode("utf-8")
            for placeholder, value in (substitutions or {}).items():
                text = text.replace(placeholder, value)
            if normalize(text) != normalize(got.decode("utf-8")):
                problems.append(f"{shown(rel)}: differs from what the org holds")
        except UnicodeDecodeError:
            if want != got:
                problems.append(f"{shown(rel)}: differs (not UTF-8 text)")
    return problems


def failure(what, body, err, code):
    return [f"{what} failed: {shown(str(body.get('message') or err.strip() or code))}"]


def run_test(sf, org, username, test_dir, run=subprocess.run):
    expected = test_dir / "expected"
    try:
        project = project_of(expected)
        with tempfile.TemporaryDirectory() as tmp:
            root, directory = stage(expected, project, tmp)
            env = dict(os.environ)
            names = [r["replaceWithEnv"] for r in project["replacements"]]
            for name in names:
                env[name] = username
            code, body, err = sf_json(
                sf, ["project", "deploy", "start", "--source-dir", directory, "--target-org", org, "--wait", "30"], run, root, env
            )
            if code != 0:
                return failure("deploy", body, err, code)
            manifest = pathlib.Path(tmp) / "manifest"
            code, body, err = sf_json(
                sf,
                ["project", "generate", "manifest", "--source-dir", directory, "--output-dir", str(manifest), "--name", "package"],
                run, root, env,
            )
            if code != 0:
                return failure("manifest", body, err, code)
            retrieved = pathlib.Path(tmp) / "retrieved"
            (retrieved / directory).mkdir(parents=True)
            (retrieved / "sfdx-project.json").write_text(project_file(directory, project))
            code, body, err = sf_json(
                sf,
                ["project", "retrieve", "start", "--manifest", str(manifest / "package.xml"), "--target-org", org, "--wait", "30"],
                run, retrieved, env,
            )
            if code != 0:
                return failure("retrieve", body, err, code)
            return compare(expected / directory, retrieved / directory, {"${" + n + "}": username for n in names})
    except TestError as err:
        return [str(err)]


def main(argv=None, run=subprocess.run):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--registry", required=True)
    parser.add_argument("--org", required=True)
    parser.add_argument("--username")
    parser.add_argument("--sf", default="sf")
    args = parser.parse_args(argv)
    found = tests(args.registry)
    if not found:
        print("scratch_tests: no tests found", file=sys.stderr)
        return 2
    try:
        username = args.username or org_username(args.sf, args.org, run)
    except TestError as err:
        print(f"scratch_tests: {err}", file=sys.stderr)
        return 2
    failed = 0
    for test_dir in found:
        name = shown(test_dir.relative_to(pathlib.Path(args.registry) / "templates").as_posix())
        problems = run_test(args.sf, args.org, username, test_dir, run)
        if problems:
            failed += 1
            for problem in problems:
                print(f"FAIL {name}: {problem}", file=sys.stderr)
        else:
            print(f"ok   {name}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
