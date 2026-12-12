# sf-eca-registry-kit

Reusable workflows, scripts and a static site builder for a registry of External Client App
templates for the `sf eca` plugin (`@composable-delivery/sf-cli-plugin-eca`). The official
registry, `composable-delivery/sf-eca-registry`, adopts the kit; so can any third-party registry
that follows the same layout.

## What is here

```
.github/workflows/{validate,review,release,site}.yml   on: workflow_call
.github/workflows/lock-plugin.yml   resolves plugin/package-lock.json (workflow_dispatch)
.github/workflows/ci.yml            unit tests and zizmor for this repository
.github/actions/install-sf          installs the Salesforce CLI and links the plugin, both from lockfiles
plugin/                     package.json and package-lock.json of the sf eca plugin
sf-cli/                     package.json and package-lock.json of the Salesforce CLI
config/project-scratch-def.json   scratch org the deploy check uses
scripts/pr_scope.py         who a pull request may change (stdlib Python)
scripts/review_gate.py      whether a maintainer's review run may check and deploy a commit
scripts/compute_bump.py     the least version a release may carry (stdlib Python)
scripts/attest_verify.py    sha512 and GitHub attestation of a bundle tarball (stdlib Python)
scripts/scratch_tests.py    deploys each template test to a scratch org and compares
site/                       Astro site that renders a release bundle; no client script
```

## Adopting the kit

A registry's workflows are callers. Each pins a full commit SHA of the kit, and the registry's
`registry.yaml` `kit.commit` is the same SHA.

```yaml
# .github/workflows/registry.yml
on:
  pull_request: { types: [opened, synchronize, reopened, edited] }
  push: { branches: [main], tags: ['v*'] }
permissions: {}
jobs:
  validate:
    permissions: { contents: read, packages: read, statuses: write }
    uses: composable-delivery/sf-eca-registry-kit/.github/workflows/validate.yml@<full-sha>
```

```yaml
# .github/workflows/review.yml
on:
  workflow_dispatch:
    inputs:
      pr: { type: number, required: true }
      sha: { type: string, required: true }
      deploy: { type: boolean, default: false }
permissions: {}
concurrency: { group: 'review-${{ inputs.sha }}', cancel-in-progress: true }
jobs:
  review:
    if: github.ref == format('refs/heads/{0}', github.event.repository.default_branch)
    permissions: { contents: read, packages: read, pull-requests: read, statuses: write }
    uses: composable-delivery/sf-eca-registry-kit/.github/workflows/review.yml@<full-sha>
    with: { pr: '${{ inputs.pr }}', sha: '${{ inputs.sha }}', deploy: '${{ inputs.deploy }}' }
```

`release.yml` and `site.yml` are called the same way. A called workflow keeps or reduces its
caller's permissions. No caller passes `secrets:`: the deploy job's environment supplies them.
Each called workflow reads `registry.yaml` and checks the kit out at the commit it names, so the
scripts that run are the ones the caller pinned. `validate` reads it from the base on a pull
request and from the pushed commit on a push; `review` from the default-branch commit it was run
from; `release` from the tag.

The plugin package must give both the registry and the kit Read under Manage Actions access.

## Why `pull_request` and a dispatched review

The plugin is an internal package. A fork's `pull_request` run cannot be trusted with it: the fork
controls the workflow file, so a read of the package would let the fork upload it. No job that
runs for a fork installs the plugin or holds a secret.

- Every pull request runs `Who changed what`, the kit's stdlib scope check, with a read-only token.
  For a fork it is advisory, because the fork can edit the calling workflow.
- A pull request from a branch of the registry also runs the plugin's check, and sets the commit
  status `registry/check` on its head.
- For a fork, a maintainer runs `review.yml` for the pull request and the head commit they read.
  It runs from the default branch, so the workflow is trusted, and checks the commit as data.
- The ruleset requires `registry/check` from GitHub Actions. A status belongs to one commit, so a
  new push needs a new check.
- Set the fork approval policy to all external contributors.
- A `registry/check` status belongs to one commit and is not re-evaluated when the base changes.
  Dependabot pull requests need a maintainer's review run.

The pull request's head is checked out as data into `pr/`: templates are YAML the plugin parses,
and nothing from it is executed.

## Checks

- `validate.yml`: `pr_scope.py` (the author's numeric id from the event, never a commit field,
  against the base's `.publisher.yaml` and `maintainers.yaml`; a submitter changes only files under
  `templates/<their login>/`, never `.publisher.yaml`; links, gitlinks, other modes and unsafe file
  names are refused for everyone), then, for a branch of the registry, the plugin's
  `sf eca template registry check` with `--base` and `--pr-event`, and `registry/check`. On a push
  it checks the pushed tree.
- `review.yml`: `review_gate.py` accepts a maintainer's run for an open pull request whose head is
  the given `sha`. The check job runs the scope check and the plugin's check of that commit and sets
  `registry/check`. With `deploy=true` and a maintainer's approval of that exact commit (or a
  maintainer as author), the deploy job runs in the `scratch-deploy` environment: it repeats both
  checks, signs in to the Dev Hub with the environment's secrets `SF_CONSUMER_KEY` and `SF_JWT_KEY`
  and variables `SF_USERNAME` and `SF_INSTANCE_URL`, creates a scratch org (with
  `SF_SCRATCH_SIGNUP_CONNECTED_APP` and `SF_SCRATCH_SIGNUP_CALLBACK_URL` set), signs out, deploys
  and compares each template test, and deletes the org. It sets `registry/scratch-deploy`.
- `release.yml`: on a tag `vX.Y.Z`, builds, refuses a tag below the computed minimum
  (`compute_bump.py`), packs, attests with `actions/attest-build-provenance`, publishes to GitHub
  Packages and attaches the identical tarball to the GitHub Release.
- `site.yml`: on a push to the default branch only, builds the bundle and the site and deploys
  Pages.

Every workflow sets `permissions: {}` and grants each job its own. Actions are pinned to full
commit SHAs.

## Tests

```
python3 -m unittest discover -s scripts -p 'test_*.py'
cd site && npm ci && npm test
actionlint
uvx zizmor .
```

The site test builds against hostile bundles (script tags, event handlers, `javascript:` links,
markdown, a path-traversing id) and checks that every string is text.
