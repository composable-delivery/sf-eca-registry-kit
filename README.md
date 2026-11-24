# sf-eca-registry-kit

Reusable workflows, scripts and a static site builder for a registry of External Client App
templates for the `sf eca` plugin (`@composable-delivery/sf-cli-plugin-eca`). The official
registry, `composable-delivery/sf-eca-registry`, adopts the kit; so can any third-party registry
that follows the same layout.

## What is here

```
.github/workflows/{validate,release,site,scratch-deploy}.yml   on: workflow_call
plugin.version              the plugin version the workflows install from GitHub Packages
config/project-scratch-def.json   scratch org the deploy check uses
scripts/pr_scope.py         who a pull request may change (stdlib Python)
scripts/compute_bump.py     the least version a release may carry (stdlib Python)
scripts/attest_verify.py    sha512 and GitHub attestation of a bundle tarball (stdlib Python)
scripts/scratch_tests.py    deploys each template test to a scratch org and compares
site/                       Astro site that renders a release bundle; no client script
```

## Adopting the kit

A registry's whole workflow is a caller. It pins a full commit SHA of the kit:

```yaml
# .github/workflows/registry.yml
on:
  pull_request_target: { types: [opened, synchronize, reopened, labeled] }
  push: { branches: [main], tags: ['v*'] }
jobs:
  registry:
    permissions: { contents: read, pull-requests: write }
    uses: composable-delivery/sf-eca-registry-kit/.github/workflows/validate.yml@<full-sha>
    secrets: inherit
```

with `release.yml`, `site.yml` and `scratch-deploy.yml` called the same way, each job granting the
permissions its workflow asks for (a called workflow can only keep or reduce its caller's). The registry's
`registry.yaml` names the kit repository and the same commit under `kit:`; every called workflow
reads it from the base branch and checks the kit out at that commit, so the scripts that run are
the ones the caller pinned.

## Why `pull_request_target`

The workflow file and the kit's code come from the base branch, so a fork cannot edit the check
away. A pull request's head is checked out as data into `pr/`: templates are YAML that the plugin
parses, and nothing from it is executed. The jobs carry `contents: read` and
`pull-requests: write` and no secrets. Branch protection requires the check and a code-owner
review.

## Checks

- `validate.yml`: `pr_scope.py` (the author's numeric id from the event, never a commit field,
  against the base's `.publisher.yaml` and `maintainers.yaml`; a submitter changes only files under
  `templates/<their login>/`, never `.publisher.yaml`), then the plugin's
  `sf eca template registry check` with `--base` and `--pr-event`.
- `scratch-deploy.yml`: runs when a maintainer adds the label `approve-deploy`; records the head
  SHA, waits for the protected environment `scratch-deploy`, aborts if the head moved, creates a
  scratch org after signing in to the Dev Hub with the secret `DEVHUB_SFDX_AUTH_URL` (an SFDX auth URL read
  from standard input), deploys and compares each template test, deletes the org.
- `release.yml`: on a tag `vX.Y.Z`, builds, refuses a tag below the computed minimum
  (`compute_bump.py`), packs, attests with `actions/attest-build-provenance`, publishes to GitHub
  Packages and attaches the identical tarball to the GitHub Release.
- `site.yml`: on a push to the default branch only, builds the bundle and the site and deploys
  Pages.

## Tests

```
python3 -m unittest discover -s scripts -p 'test_*.py'
cd site && npm ci && npm test
actionlint
```

The site test builds against hostile bundles (script tags, event handlers, `javascript:` links,
markdown, a path-traversing id) and checks that every string is text.

## Not exercised yet

The workflows have been linted with `actionlint` and the scripts are tested, but no workflow has
run: the repositories, environments, secrets and the first release are created separately.
`plugin.version` names the plugin version the workflows install from GitHub Packages (`npm.pkg.github.com`, scoped to `@composable-delivery`, authenticated with the run's `GITHUB_TOKEN`). The package must grant the registry repository read access under Actions access, and a calling job needs `packages: read`. The token is written to a temporary npm config for the install step only and removed after it.
