# Changelog

## Unreleased

- Registry callers run on `pull_request` with a read-only token. `validate` runs the scope check with a read-only token and no package access; for a branch of the registry it also runs the plugin's check and sets the commit status `registry/check`.
- `review` replaces `scratch-deploy`. A maintainer runs it for one pull request and head commit: it checks the commit as data, sets `registry/check`, and with `deploy=true` and a maintainer's approval of that commit deploys every test to a scratch org in the `scratch-deploy` environment. The Dev Hub signs in with `SF_CONSUMER_KEY`, `SF_JWT_KEY`, `SF_USERNAME` and `SF_INSTANCE_URL`.
- `review_gate.py` decides whether a review run may check and deploy a commit.
- The plugin and the Salesforce CLI install from lockfiles with `npm ci --ignore-scripts`, through the composite action `install-sf`; the plugin is linked with `sf plugins link --no-install`. `plugin/package.json` pins the plugin version, and `lock-plugin.yml` writes `plugin/package-lock.json`.
- `pr_scope.py` reads each checkout with `git ls-tree`: no folder is skipped, a link, a gitlink, another mode or an unsafe file name is refused, a mode change is a change, and `--head-sha` pins the head commit. Every printed path is escaped.
- `scratch_tests.py` reads source-format tests (`expected/sfdx-project.json`), validates that file, deploys from an `sfdx-project.json` the kit writes, and sets run-as placeholders to the scratch org's admin.
- Every workflow sets `permissions: {}` with per-job grants; checkouts do not persist credentials; `setup-node` does not cache; plugin output runs inside `stop-commands`; `npm pack` and `npm publish` run with `--ignore-scripts`.
- `ci.yml` runs the unit tests and zizmor.
- A registry keeps each template in one folder, `templates/<login>/<id>/`, with `template.yaml`, `tests/` and a `README.md`; `pr_scope.py`, `scratch_tests.py` and the site read that layout.
- The site renders the `summary.json` of each template, and `compute_bump.py` accepts a first release from 0.0.1.
- Reusable workflows `validate`, `release`, `site` and `scratch-deploy`.
- `pr_scope.py`, `compute_bump.py`, `attest_verify.py` and `scratch_cases.py`.
- A static site that renders a registry release bundle.
