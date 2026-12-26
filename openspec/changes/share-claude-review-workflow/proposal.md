# Proposal

## Why

The playbook pushes a full copy of the 412-line Claude review workflow to every
repository that uses it, so each change to it needs a pull request per
repository: 74 so far in 18 public repositories, all since 2026-11-29. A
reusable workflow in this repository turns that into one pull request.

## What Changes

- The review logic moves to a reusable workflow in this repository.
- The file the playbook keeps in the other repositories,
  `.github/workflows/claude-review.yml`, becomes a short caller that references
  the reusable workflow at `@main`. A merge here takes effect in every
  repository at its next review, without a playbook run.
- This repository calls the reusable workflow by local path, so a pull request
  that changes the review is reviewed with the changed version.
- The default model and effort move into the reusable workflow. A repository's
  caller names an option only when its configuration sets it. The meaning of
  the `claude_review` settings stays the same.
- Repositories whose Renovate pins actions by commit get a one-time rule that
  leaves references to this repository unpinned. The playbook does not manage
  Renovate configuration, so this is done by hand.

What a review does, posts and costs does not change.

This is the pilot. Out of scope: the `prek`, `betterleaks`, `docs-check`,
`dependency-review` and `sonar` workflows, and workflows the repositories own
themselves (release, pages, CodeQL).

## Capabilities

### New Capabilities

- `shared-workflows`: how managed repositories use workflows whose logic is
  kept in this repository: where they are referenced, how changes reach the
  repositories, and which options, permissions and secrets are passed on.

### Modified Capabilities

None.

## Impact

- **Workflows here**: a new reusable workflow; this repository's own
  `claude-review.yml` becomes a caller.
- **Playbook**: the `claude-review.yml.j2` template, the handling of the
  `claude_review` defaults in `filter_plugins/github.py`, and the comments in
  `group_vars/all/standard.yml`.
- **Documentation**: the README section on the Claude review.
- **Other repositories**: one last pull request each (a direct commit where the
  default branch is unprotected), and a Renovate rule where needed.
- **Dependency**: reviews everywhere depend on this repository staying public
  and its `main` branch working.
