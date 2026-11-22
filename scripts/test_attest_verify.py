"""Tests for attest_verify.py (stdlib unittest), with a stand-in for `gh`."""
import contextlib
import hashlib
import importlib.util
import io
import pathlib
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("attest_verify", HERE / "attest_verify.py")
av = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(av)


class AttestVerify(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.tarball = self.tmp / "bundle.tgz"
        self.tarball.write_bytes(b"bundle bytes")
        self.sha = hashlib.sha512(b"bundle bytes").hexdigest()
        self.calls = []

    def run_main(self, returncode, sha=None, repo="composable-delivery/sf-eca-registry"):
        def fake(cmd, **kwargs):
            self.calls.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode, stdout="", stderr="no attestation" if returncode else "")

        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = av.main(["--tarball", str(self.tarball), "--sha512", sha or self.sha, "--repo", repo], run=fake)
        return code, err.getvalue()

    def test_verifies_the_hash_and_then_the_attestation(self):
        self.assertEqual(self.run_main(0)[0], 0)
        self.assertEqual(self.calls[0][:3], ["gh", "attestation", "verify"])
        self.assertEqual(self.calls[0][-2:], ["--repo", "composable-delivery/sf-eca-registry"])

    def test_a_hash_mismatch_never_asks_gh(self):
        code, err = self.run_main(0, sha="0" * 128)
        self.assertEqual(code, 1)
        self.assertIn("does not match the sha512", err)
        self.assertEqual(self.calls, [])

    def test_a_missing_attestation_is_refused(self):
        code, err = self.run_main(1)
        self.assertEqual(code, 1)
        self.assertIn("no valid attestation", err)

    def test_bad_arguments_exit_2(self):
        self.assertEqual(self.run_main(0, sha="abc")[0], 2)
        self.assertEqual(self.run_main(0, repo="not a repo")[0], 2)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(av.main(["--tarball", str(self.tmp / "none"), "--sha512", self.sha, "--repo", "a/b"]), 2)


if __name__ == "__main__":
    unittest.main()
