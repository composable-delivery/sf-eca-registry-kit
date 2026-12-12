"""Tests for review_gate.py (stdlib unittest)."""
import contextlib
import importlib.util
import io
import json
import pathlib
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("review_gate", HERE / "review_gate.py")
rg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rg)

SHA = "a" * 40
OLD = "b" * 40
BASE = "c" * 40
REPO = "acme/registry"
MAINTAINER = 900
OTHER_MAINTAINER = 901
AUTHOR = 11


def pull(**over):
    data = {
        "number": 7,
        "state": "open",
        "base": {"sha": BASE, "ref": "main"},
        "head": {"sha": SHA, "repo": {"full_name": "fork/registry"}},
        "user": {"id": AUTHOR},
    }
    data.update(over)
    return data


def review(user, state, commit=SHA):
    return {"user": {"id": user}, "state": state, "commit_id": commit}


class ReviewGate(unittest.TestCase):
    def decide(self, pr=None, reviews=(), actor=MAINTAINER, deploy=False, sha=SHA, ref="refs/heads/main"):
        return rg.decide(pr or pull(), list(reviews), [MAINTAINER, OTHER_MAINTAINER], REPO, "main", ref, sha, actor, deploy)[1]

    def test_check_needs_no_review(self):
        self.assertEqual(self.decide(), [])

    def test_deploy_with_a_maintainer_approval_of_that_commit_is_allowed(self):
        self.assertEqual(self.decide(reviews=[review(MAINTAINER, "APPROVED")], deploy=True), [])

    def test_an_approval_of_an_older_commit_is_refused(self):
        reasons = self.decide(reviews=[review(MAINTAINER, "APPROVED", OLD)], deploy=True)
        self.assertEqual(reasons, [f"no maintainer approved {SHA}; approve that commit, then run again"])

    def test_an_approval_by_a_non_maintainer_is_refused(self):
        reasons = self.decide(reviews=[review(AUTHOR + 1, "APPROVED")], deploy=True)
        self.assertEqual(reasons, [f"no maintainer approved {SHA}; approve that commit, then run again"])

    def test_a_later_changes_requested_by_a_maintainer_is_refused(self):
        reviews = [review(MAINTAINER, "APPROVED"), review(OTHER_MAINTAINER, "APPROVED"), review(MAINTAINER, "CHANGES_REQUESTED")]
        reasons = self.decide(reviews=reviews, deploy=True)
        self.assertEqual(reasons, [f"no maintainer approved {SHA}; approve that commit, then run again"])

    def test_a_maintainer_authored_pull_request_deploys_without_a_review(self):
        self.assertEqual(self.decide(pr=pull(user={"id": MAINTAINER}), deploy=True), [])

    def test_a_runner_who_is_not_a_maintainer_is_refused(self):
        self.assertEqual(self.decide(actor=AUTHOR), ["only a maintainer runs a review"])

    def test_a_moved_head_is_refused(self):
        self.assertEqual(self.decide(sha=OLD), [f"the pull request's head is {SHA}, not {OLD}"])

    def test_a_closed_pull_request_is_refused(self):
        self.assertEqual(self.decide(pr=pull(state="closed")), ["the pull request is not open"])

    def test_a_run_from_another_branch_is_refused(self):
        self.assertEqual(self.decide(ref="refs/heads/topic"), ["run the review from main"])

    def test_a_dismissed_approval_is_refused(self):
        reviews = [review(MAINTAINER, "APPROVED"), review(MAINTAINER, "DISMISSED")]
        reasons = self.decide(reviews=reviews, deploy=True)
        self.assertEqual(reasons, [f"no maintainer approved {SHA}; approve that commit, then run again"])

    def test_a_change_request_cleared_by_a_later_approval_is_allowed(self):
        reviews = [review(MAINTAINER, "CHANGES_REQUESTED"), review(MAINTAINER, "APPROVED")]
        self.assertEqual(self.decide(reviews=reviews, deploy=True), [])

    def test_a_review_with_no_user_is_ignored(self):
        reviews = [{"user": None, "state": "APPROVED", "commit_id": SHA}, review(MAINTAINER, "APPROVED")]
        self.assertEqual(self.decide(reviews=reviews, deploy=True), [])
        orphan = [{"user": None, "state": "CHANGES_REQUESTED", "commit_id": SHA}]
        self.assertEqual(self.decide(reviews=orphan, deploy=True), [f"no maintainer approved {SHA}; approve that commit, then run again"])

    def test_a_fork_pull_request_against_another_branch_is_refused(self):
        pr = pull(base={"sha": BASE, "ref": "next"})
        self.assertEqual(self.decide(pr=pr), ["a pull request from a fork is checked only against main"])

    def test_a_bad_sha_exits_2(self):
        with self.assertRaises(rg.pr_scope.InputError):
            self.decide(sha="abc")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.write(root, pull(), [])
            args = self.args(root, "abc")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(rg.main(args), 2)

    def test_output_file_holds_exactly_base_sha_and_author_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.write(root, pull(), [])
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(rg.main(self.args(root, SHA)), 0)
            self.assertEqual((root / "out").read_text(), f"base_sha={BASE}\nauthor_id={AUTHOR}\n")
            self.assertIn(f"allowed: pull request 7 at {SHA}", out.getvalue())

    def test_slurped_pages_are_flattened(self):
        pages = [[review(MAINTAINER, "COMMENTED")], [review(OTHER_MAINTAINER, "APPROVED")]]
        self.assertEqual(len(rg.flatten_reviews(pages)), 2)
        self.assertEqual(len(rg.flatten_reviews([review(MAINTAINER, "APPROVED")])), 1)
        self.assertEqual(self.decide(reviews=rg.flatten_reviews(pages), deploy=True), [])

    def write(self, root, pr, reviews):
        (root / "pull.json").write_text(json.dumps(pr))
        (root / "reviews.json").write_text(json.dumps(reviews))
        (root / "maintainers.yaml").write_text(f"schema: 1\nmaintainers: [{MAINTAINER}]\n")

    def args(self, root, sha):
        return [
            "--pull", str(root / "pull.json"), "--reviews", str(root / "reviews.json"),
            "--maintainers", str(root / "maintainers.yaml"), "--repository", REPO,
            "--default-branch", "main", "--ref", "refs/heads/main", "--sha", sha, "--actor-id", str(MAINTAINER), "--output", str(root / "out"),
        ]


if __name__ == "__main__":
    unittest.main()
