"""Dry run of pr_scope.py against recorded pull_request events (stdlib unittest).

    python3 -m unittest discover -s scripts -p 'test_*.py'
"""
import importlib.util
import contextlib
import io
import pathlib
import shutil
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
EVENTS = HERE / "testdata" / "events"
SPEC = importlib.util.spec_from_file_location("pr_scope", HERE / "pr_scope.py")
ps = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ps)

RECORD = """schema: 1
account:
  login: {login}
  id: {id}
  type: Organization
displayName: {login}
submitters: {submitters}
"""


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=test", "-c", "user.email=test@example.invalid",
         "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
        check=True, capture_output=True,
    )


def commit(root):
    git(root, "add", "-A", "-f")
    git(root, "commit", "-q", "--allow-empty", "-m", "change")


def put(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def make_base(root):
    put(root, "maintainers.yaml", "schema: 1\nmaintainers: [900]\n")
    put(root, "registry.yaml", "schema: 1\n")
    put(root, "templates/composable-delivery/.publisher.yaml", RECORD.format(login="composable-delivery", id=187244360, submitters="[11, 12]"))
    put(root, "templates/composable-delivery/web-app/template.yaml", "kind: ExternalClientAppTemplate\n")
    put(root, "templates/example-org/.publisher.yaml", RECORD.format(login="example-org", id=4242, submitters="[]"))
    put(root, "templates/example-org/service/template.yaml", "kind: ExternalClientAppTemplate\n")
    put(root, "templates/composable-delivery/web-app/README.md", "review\n")


@unittest.skipUnless(shutil.which("git"), "needs git")
class PrScope(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.base = self.tmp / "base"
        self.head = self.tmp / "pr"
        make_base(self.base)
        git(self.base, "init", "-q", "-b", "main")
        commit(self.base)
        shutil.copytree(self.base, self.head, symlinks=True)

    def run_event(self, name, *extra):
        commit(self.head)
        return ps.main(["--event", str(EVENTS / f"{name}.json"), "--base", str(self.base), "--head", str(self.head), *extra])

    def edit(self, rel, extra="\n# changed\n"):
        path = self.head / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as handle:
            handle.write(extra)

    def refusals(self, name):
        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            code = self.run_event(name)
        return code, buffer.getvalue()

    def test_a_submitter_changing_their_own_folder_is_allowed(self):
        self.edit("templates/composable-delivery/web-app/template.yaml")
        self.edit("templates/composable-delivery/web-app/README.md")
        self.assertEqual(self.run_event("submitter"), 0)

    def test_no_change_is_allowed(self):
        self.assertEqual(self.run_event("fork-author"), 0)

    def test_a_fork_author_who_is_not_a_submitter_is_refused(self):
        self.edit("templates/composable-delivery/web-app/template.yaml")
        code, text = self.refusals("fork-author")
        self.assertEqual(code, 1)
        self.assertIn("user 999 is not a submitter of composable-delivery", text)

    def test_a_submitter_changing_the_wrong_folder_is_refused(self):
        self.edit("templates/example-org/service/template.yaml")
        code, text = self.refusals("submitter")
        self.assertEqual(code, 1)
        self.assertIn("user 11 is not a submitter of example-org", text)

    def test_two_folders_in_one_pull_request_are_refused(self):
        self.edit("templates/composable-delivery/web-app/template.yaml")
        self.edit("templates/example-org/service/template.yaml")
        code, text = self.refusals("submitter")
        self.assertEqual(code, 1)
        self.assertIn("one publisher folder", text)

    def test_an_edited_publisher_record_is_refused_unless_a_maintainer_edits_only_it(self):
        self.edit("templates/composable-delivery/.publisher.yaml")
        code, text = self.refusals("submitter")
        self.assertEqual(code, 1)
        self.assertIn("only the registry's maintainers change this file", text)
        self.assertEqual(self.run_event("maintainer"), 0)
        self.edit("templates/composable-delivery/web-app/template.yaml")
        code, text = self.refusals("maintainer")
        self.assertEqual(code, 1)
        self.assertIn("changes nothing else", text)

    def test_a_widened_submitters_list_is_decided_by_the_base(self):
        record = self.head / "templates/composable-delivery/.publisher.yaml"
        record.write_text(record.read_text().replace("[11, 12]", "[11, 12, 999]"))
        self.edit("templates/composable-delivery/web-app/template.yaml")
        code, text = self.refusals("fork-author")
        self.assertEqual(code, 1)
        self.assertIn("only the registry's maintainers", text)

    def test_the_maintainers_list_is_for_maintainers(self):
        self.edit("maintainers.yaml")
        self.assertEqual(self.refusals("submitter")[0], 1)
        self.assertEqual(self.run_event("maintainer"), 0)

    def test_paths_outside_the_three_folders_need_a_maintainer(self):
        self.edit("templates/composable-delivery/web-app/template.yaml")
        self.edit(".github/workflows/registry.yml")
        code, text = self.refusals("submitter")
        self.assertEqual(code, 1)
        self.assertIn(".github/workflows/registry.yml", text)
        shutil.rmtree(self.head / "templates")
        shutil.copytree(self.base / "templates", self.head / "templates")
        self.assertEqual(self.run_event("maintainer"), 0)

    def test_a_folder_the_base_does_not_have_is_refused(self):
        self.edit("templates/new-publisher/x/template.yaml")
        code, text = self.refusals("submitter")
        self.assertEqual(code, 1)
        self.assertIn("not a publisher of this registry", text)

    def test_a_record_in_a_shape_the_kit_does_not_read_is_not_trusted(self):
        record = self.base / "templates/composable-delivery/.publisher.yaml"
        record.write_text(record.read_text().replace("submitters: [11, 12]", "submitters: &x [11, 12]"))
        commit(self.base)
        shutil.copyfile(record, self.head / "templates/composable-delivery/.publisher.yaml")
        self.edit("templates/composable-delivery/web-app/template.yaml")
        self.assertEqual(self.refusals("submitter")[0], 1)

    def test_a_link_in_the_checkout_is_refused(self):
        (self.head / "templates/composable-delivery/web-app/link.yaml").symlink_to("template.yaml")
        self.edit("templates/composable-delivery/web-app/template.yaml")
        code, text = self.refusals("submitter")
        self.assertEqual(code, 1)
        self.assertIn("a link is not allowed", text)

    def test_a_gitlink_is_refused(self):
        nested = self.head / "templates/composable-delivery/web-app/sub"
        nested.mkdir()
        git(nested, "init", "-q", "-b", "main")
        git(nested, "commit", "-q", "--allow-empty", "-m", "nested")
        code, text = self.refusals("submitter")
        self.assertEqual(code, 1)
        self.assertIn("submodule (gitlink)", text)

    def test_node_modules_bundle_and_dist_are_not_skipped(self):
        for rel in ("node_modules/x/index.js", "bundle/x", "dist/x"):
            put(self.head, rel, "x\n")
        code, text = self.refusals("submitter")
        self.assertEqual(code, 1)
        for rel in ("node_modules/x/index.js", "bundle/x", "dist/x"):
            self.assertIn(rel, text)
        self.assertEqual(self.run_event("maintainer"), 0)

    def test_a_mode_change_is_a_change(self):
        (self.head / "templates/example-org/service/template.yaml").chmod(0o755)
        code, text = self.refusals("submitter")
        self.assertEqual(code, 1)
        self.assertIn("not a submitter of example-org", text)

    def test_a_file_name_with_a_newline_is_refused_and_escaped(self):
        put(self.head, "templates/composable-delivery/web-app/a\n::error::pwned.yaml", "x\n")
        code, text = self.refusals("maintainer")
        self.assertEqual(code, 1)
        self.assertIn("\\x0a::error::pwned", text)
        self.assertFalse([line for line in text.splitlines() if line.startswith("::")])

    def test_shown_escapes_control_characters(self):
        self.assertEqual(ps.shown("a\nb\x1b\\c\x85"), "a\\x0ab\\x1b\\x5cc\\x85")

    def test_malformed_ls_tree_output_is_unusable_input(self):
        done = subprocess.CompletedProcess([], 0, stdout=b"100644 blob\n", stderr=b"")
        original = ps.subprocess.run
        ps.subprocess.run = lambda *a, **k: done
        try:
            with self.assertRaises(ps.InputError):
                ps.tree(self.base)
            args = ["--event", str(EVENTS / "maintainer.json"), "--base", str(self.base), "--head", str(self.head)]
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(ps.main(args), 2)
        finally:
            ps.subprocess.run = original

    def test_head_sha_must_match(self):
        self.assertEqual(self.run_event("maintainer", "--head-sha", "0" * 40), 2)
        sha = git(self.head, "rev-parse", "HEAD").stdout.decode().strip()
        args = ["--event", str(EVENTS / "maintainer.json"), "--base", str(self.base), "--head", str(self.head)]
        self.assertEqual(ps.main([*args, "--head-sha", sha]), 0)

    def test_unusable_input_exits_2(self):
        self.assertEqual(ps.main(["--event", str(self.tmp / "none.json"), "--base", str(self.base), "--head", str(self.head)]), 2)
        bad = self.tmp / "event.json"
        bad.write_text('{"pull_request": {"user": {"id": "11"}}}')
        self.assertEqual(ps.main(["--event", str(bad), "--base", str(self.base), "--head", str(self.head)]), 2)
        self.assertEqual(ps.main(["--event", str(EVENTS / "submitter.json"), "--base", str(self.tmp / "x"), "--head", str(self.head)]), 2)
        plain = self.tmp / "plain"
        plain.mkdir()
        self.assertEqual(ps.main(["--event", str(EVENTS / "submitter.json"), "--base", str(self.base), "--head", str(plain)]), 2)


if __name__ == "__main__":
    unittest.main()
