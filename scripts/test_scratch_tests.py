"""Tests for scratch_tests.py (stdlib unittest), with a stand-in for `sf`."""
import contextlib
import importlib.util
import io
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("scratch_tests", HERE / "scratch_tests.py")
sc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sc)

PROJECT = {
    "packageDirectories": [{"path": "force-app", "default": True}, {"path": "unpackaged/ecas"}],
    "sourceApiVersion": "68.0",
}
APP = "unpackaged/ecas/externalClientApps/A.eca-meta.xml"


class ScratchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.case = self.tmp / "templates/acme/web/tests/default"
        self.expected = self.case / "expected"
        self.write_project(PROJECT)
        (self.expected / APP).parent.mkdir(parents=True)
        (self.expected / APP).write_text("<A>\n  <x>1</x>\n</A>\n")
        self.retrieved = "<A><x>1</x></A>"
        self.fail_deploy = False
        self.calls = []
        self.deploy_project = None

    def write_project(self, data):
        self.expected.mkdir(parents=True, exist_ok=True)
        (self.expected / "sfdx-project.json").write_text(json.dumps(data))

    def fake_sf(self, cmd, **kwargs):
        cwd, env = kwargs.get("cwd"), kwargs.get("env")
        self.calls.append((cmd, cwd, env))
        verb = cmd[1:4]
        if cmd[1] == "org" and cmd[2] == "display":
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"result": {"username": "admin@scratch.example"}}), stderr="")
        if "deploy" in cmd:
            self.deploy_project = json.loads((pathlib.Path(cwd) / "sfdx-project.json").read_text())
            if self.fail_deploy:
                return subprocess.CompletedProcess(cmd, 1, stdout=json.dumps({"message": "boom"}), stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")
        if "manifest" in cmd:
            out = pathlib.Path(cmd[cmd.index("--output-dir") + 1])
            out.mkdir(parents=True)
            (out / "package.xml").write_text("<Package/>")
            return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")
        self.assertEqual(verb, ["project", "retrieve", "start"])
        target = pathlib.Path(cwd) / APP
        target.parent.mkdir(parents=True)
        target.write_text(self.retrieved)
        return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")

    def run_main(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = sc.main(["--registry", str(self.tmp), "--org", "scratch"], run=self.fake_sf)
        return code, err.getvalue()

    def deploys(self):
        return [c for c in self.calls if "deploy" in c[0]]

    def test_a_matching_test_passes(self):
        self.assertEqual(self.run_main()[0], 0)

    def test_a_difference_fails(self):
        self.retrieved = "<A><x>2</x></A>"
        code, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("A.eca-meta.xml: differs from what the org holds", err)

    def test_a_failed_deploy_fails(self):
        self.fail_deploy = True
        code, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("deploy failed: boom", err)

    def test_no_tests_is_unusable_input(self):
        shutil.rmtree(self.tmp / "templates")
        self.assertEqual(self.run_main()[0], 2)

    def test_a_key_other_than_the_three_is_refused_before_any_deploy(self):
        self.write_project({**PROJECT, "plugins": {}})
        code, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("plugins is not allowed", err)
        self.assertEqual(self.deploys(), [])

    def test_replace_with_file_is_refused(self):
        replacement = {"filename": "unpackaged/ecas/a.xml", "stringToReplace": "x", "replaceWithFile": "/etc/passwd"}
        self.write_project({**PROJECT, "replacements": [replacement]})
        code, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("a replacement has exactly", err)
        self.assertEqual(self.deploys(), [])

    def test_a_package_path_with_dot_dot_is_refused(self):
        self.write_project({**PROJECT, "packageDirectories": [{"path": "../x", "default": True}]})
        code, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("is not allowed", err)
        self.assertEqual(self.deploys(), [])

    def test_a_link_in_expected_is_refused_before_any_deploy(self):
        (self.expected / "unpackaged/ecas/link").symlink_to("/etc/passwd")
        code, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("a link or special file is not allowed", err)
        self.assertEqual(self.deploys(), [])

    def test_the_staged_project_file_is_the_kits(self):
        self.write_project({**PROJECT, "replacements": []})
        self.assertEqual(self.run_main()[0], 0)
        self.assertLessEqual(set(self.deploy_project), sc.PROJECT_KEYS)
        self.assertEqual(self.deploy_project["packageDirectories"], [{"path": "unpackaged/ecas", "default": True}])

    def test_a_run_as_placeholder_is_set_and_substituted(self):
        env = "ECA_RUN_AS_USER__A"
        replacement = {"filename": APP, "stringToReplace": "${" + env + "}", "replaceWithEnv": env}
        self.write_project({**PROJECT, "replacements": [replacement]})
        (self.expected / APP).write_text("<A><x>${" + env + "}</x></A>")
        self.retrieved = "<A><x>admin@scratch.example</x></A>"
        self.assertEqual(self.run_main()[0], 0)
        deploy_env = self.deploys()[0][2]
        self.assertEqual(deploy_env[env], "admin@scratch.example")

    def test_a_file_that_is_not_utf8_compares_as_bytes(self):
        binary = self.expected / "unpackaged/ecas/staticresources/b.bin"
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b"\xff\xfe\x00")
        original = self.fake_sf

        def with_binary(cmd, **kwargs):
            done = original(cmd, **kwargs)
            if "retrieve" in cmd:
                out = pathlib.Path(kwargs["cwd"]) / "unpackaged/ecas/staticresources/b.bin"
                out.parent.mkdir(parents=True)
                out.write_bytes(self.binary_back)
            return done

        self.fake_sf = with_binary
        self.binary_back = b"\xff\xfe\x00"
        self.assertEqual(self.run_main()[0], 0)
        self.calls.clear()
        self.binary_back = b"\xff\xfe\x01"
        code, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("b.bin: differs (not UTF-8 text)", err)

    def test_a_test_name_with_a_newline_is_printed_escaped(self):
        odd = self.tmp / "templates/acme/web/tests/a\nb"
        shutil.copytree(self.case, odd)
        code, out = 0, io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = sc.main(["--registry", str(self.tmp), "--org", "scratch"], run=self.fake_sf)
        self.assertEqual(code, 0)
        self.assertIn("a\\x0ab", out.getvalue())
        self.assertNotIn("a\nb", out.getvalue())


if __name__ == "__main__":
    unittest.main()
