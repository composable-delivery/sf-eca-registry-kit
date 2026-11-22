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


class ScratchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.case = self.tmp / "templates/acme/web/tests/default"
        (self.case / "expected/externalClientApps").mkdir(parents=True)
        (self.case / "expected/package.xml").write_text("<Package/>")
        (self.case / "expected/externalClientApps/A.eca").write_text("<A>\n  <x>1</x>\n</A>\n")
        self.retrieved = "<A><x>1</x></A>"
        self.fail_deploy = False

    def fake_sf(self, cmd, **kwargs):
        if "deploy" in cmd:
            if self.fail_deploy:
                return subprocess.CompletedProcess(cmd, 1, stdout=json.dumps({"message": "boom"}), stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")
        out = pathlib.Path(cmd[cmd.index("--target-metadata-dir") + 1])
        target = out / "unpackaged/externalClientApps"
        target.mkdir(parents=True)
        (target / "A.eca").write_text(self.retrieved)
        return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")

    def run_main(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = sc.main(["--registry", str(self.tmp), "--org", "scratch"], run=self.fake_sf)
        return code, err.getvalue()

    def test_a_matching_test_passes_whatever_the_layout(self):
        self.assertEqual(self.run_main()[0], 0)

    def test_a_difference_fails(self):
        self.retrieved = "<A><x>2</x></A>"
        code, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("A.eca: differs from what the org holds", err)

    def test_a_failed_deploy_fails(self):
        self.fail_deploy = True
        code, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("deploy failed: boom", err)

    def test_no_tests_is_unusable_input(self):
        shutil.rmtree(self.tmp / "templates")
        self.assertEqual(self.run_main()[0], 2)


if __name__ == "__main__":
    unittest.main()
