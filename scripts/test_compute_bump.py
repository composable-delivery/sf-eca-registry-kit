"""Tests for compute_bump.py (stdlib unittest)."""
import contextlib
import importlib.util
import io
import json
import pathlib
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("compute_bump", HERE / "compute_bump.py")
cb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cb)


def index(templates, schema=1):
    return {
        "schema": schema,
        "templates": [{"publisher": p, "id": i, "sha256": s * 64} for p, i, s in templates],
    }


class ComputeBump(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())

    def write(self, name, value):
        path = self.tmp / name
        path.write_text(json.dumps(value))
        return str(path)

    def run_main(self, previous, current, version, tag):
        args = ["--current", self.write("cur.json", current), "--tag", tag]
        if previous is not None:
            args += ["--previous", self.write("prev.json", previous), "--previous-version", version]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cb.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_levels(self):
        base = index([("a", "x", "1"), ("a", "y", "2")])
        self.assertEqual(cb.level_of(cb.load_index(self.write("b.json", base)), cb.load_index(self.write("c.json", index([("a", "x", "1")])))), "major")
        self.assertEqual(cb.level_of(cb.load_index(self.write("b.json", base)), cb.load_index(self.write("c.json", index([("a", "x", "1"), ("a", "y", "2"), ("a", "z", "3")])))), "minor")
        self.assertEqual(cb.level_of(cb.load_index(self.write("b.json", base)), cb.load_index(self.write("c.json", index([("a", "x", "9"), ("a", "y", "2")])))), "patch")
        self.assertEqual(cb.level_of(cb.load_index(self.write("b.json", base)), cb.load_index(self.write("c.json", index([("a", "x", "1"), ("a", "y", "2")])))), "patch")
        self.assertEqual(cb.level_of(cb.load_index(self.write("b.json", base)), cb.load_index(self.write("c.json", index([("a", "x", "1"), ("a", "y", "2")], schema=2)))), "major")

    def test_a_removed_template_needs_a_major_tag(self):
        prev = index([("a", "x", "1"), ("a", "y", "2")])
        cur = index([("a", "x", "1")])
        code, out, err = self.run_main(prev, cur, "0.4.2", "v0.5.0")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["minimum"], "1.0.0")
        self.assertIn("lower than the least version", err)
        self.assertEqual(self.run_main(prev, cur, "0.4.2", "v1.0.0")[0], 0)

    def test_an_added_template_needs_a_minor_tag(self):
        prev = index([("a", "x", "1")])
        cur = index([("a", "x", "1"), ("b", "y", "2")])
        self.assertEqual(self.run_main(prev, cur, "0.4.2", "v0.4.3")[0], 1)
        self.assertEqual(self.run_main(prev, cur, "0.4.2", "v0.5.0")[0], 0)

    def test_a_changed_or_unchanged_registry_needs_a_higher_patch(self):
        prev = index([("a", "x", "1")])
        self.assertEqual(self.run_main(prev, index([("a", "x", "2")]), "0.4.2", "v0.4.2")[0], 1)
        self.assertEqual(self.run_main(prev, index([("a", "x", "2")]), "0.4.2", "v0.4.3")[0], 0)
        self.assertEqual(self.run_main(prev, prev, "0.4.2", "v0.4.1")[0], 1)

    def test_the_first_release_may_be_any_version_from_0_0_1(self):
        cur = index([("a", "x", "1")])
        self.assertEqual(self.run_main(None, cur, "", "v0.0.1")[0], 0)
        self.assertEqual(self.run_main(None, cur, "", "v0.1.0")[0], 0)
        self.assertEqual(self.run_main(None, cur, "", "v0.0.0")[0], 1)

    def test_unusable_input_exits_2(self):
        cur = index([("a", "x", "1")])
        self.assertEqual(self.run_main(None, cur, "", "1.0")[0], 2)
        self.assertEqual(self.run_main(None, {"nope": 1}, "", "v0.0.1")[0], 2)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cb.main(["--current", self.write("c.json", cur), "--tag", "v0.0.1", "--previous", self.write("p.json", cur)]), 2)


if __name__ == "__main__":
    unittest.main()
