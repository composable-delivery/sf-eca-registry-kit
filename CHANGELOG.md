# Changelog

## Unreleased

- The workflows install the plugin from GitHub Packages with the run's `GITHUB_TOKEN`; `plugin.version` is `0.0.1-ci.1`.
- A registry keeps each template in one folder, `templates/<login>/<id>/`, with `template.yaml`, `tests/` and a `README.md`; `pr_scope.py`, `scratch_tests.py` and the site read that layout.
- The site renders the `summary.json` of each template, and `compute_bump.py` accepts a first release from 0.0.1.
- `scratch-deploy` signs in to the Dev Hub with one secret, `DEVHUB_SFDX_AUTH_URL`, in place of the three JWT secrets.
- Reusable workflows `validate`, `release`, `site` and `scratch-deploy`.
- `pr_scope.py`, `compute_bump.py`, `attest_verify.py` and `scratch_cases.py`.
- A static site that renders a registry release bundle.
