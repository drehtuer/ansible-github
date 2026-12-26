# Design

## Context

See proposal.md for the motivation. What shapes the approach:

- The template mixes fixed logic with four per-repository values: `branches`,
  `model`, `subagent_model` and `effort`. All 18 public repositories use the
  defaults. None of the private ones uses the review.
- The Claude review is not a required check, so its check name can change
  without blocking merges. That makes it the right pilot.
- 17 of the 18 public repositories use Renovate's
  `helpers:pinGitHubActionDigests`. Seven of them already switch Renovate off
  for `claude-review.yml`.
- zizmor requires every `uses:` to be pinned by commit unless told otherwise.
- All 18 public repositories allow every action and do not enforce SHA pinning.
- Tags matching `v*` cannot be moved (ruleset `releases`).

```
 managed repository                    ansible-github
 +--------------------------+          +-------------------------------+
 | claude-review.yml        |          | shared-claude-review.yml      |
 |  on: pull_request        |  @main   |  on: workflow_call            |
 |  permissions, secret     | -------> |  concurrency                  |
 |  options, if set         |          |  review (read) --> post (write)|
 +--------------------------+          +-------------------------------+
        ^                                 ^
        | playbook                        | local path
        | (template)                      | (./.github/workflows/...)
        +------------- ansible-github's own claude-review.yml
```

## Goals / Non-Goals

**Goals:**

- One place to change the review, with changes tested before they are merged.
- Callers that need no update when the review changes.
- A pattern the other five workflows can follow.

**Non-Goals:**

- Changing the prompt, the models or the posted output.
- Managing the repositories' Renovate configuration with the playbook.
- Solving the check names of required workflows (see Risks).

## Decisions

### Reusable workflow, not a composite action

The review consists of two jobs with different permissions. A composite action
runs inside one job, so the split between reading and writing would have to stay
in every repository.

### Reference `@main`

One merge updates every repository. Old states never have to be rebuilt, so
nothing is lost by not recording the version. Alternatives:

- **Commit pins**: safest, but every change needs a pull request per repository
  again, which is the problem to solve.
- **A moving `v1` tag**: the tag ruleset forbids moving it, and it has the same
  effect as a branch.

### File name `shared-claude-review.yml`

GitHub only accepts reusable workflows directly in `.github/workflows/`, and
`claude-review.yml` is taken by this repository's own caller. The prefix
`shared-` marks files that other repositories depend on.

### This repository calls it by local path

The template renders `./.github/workflows/shared-claude-review.yml` for
`ansible-github` and the `@main` reference for all others. A local path uses the
commit of the caller, so a pull request tests its own change.

zizmor prefers the newer form `$/`, which uses the same commit for a reusable
workflow, but actionlint 1.7.12 rejects it. So the line keeps `./` with
`# zizmor: ignore[self-repository]` until actionlint accepts `$/`.

### Triggers in the caller, everything else in the shared file

`on:` (with `branches`), permissions and secrets have to be in the caller. The
conditions that skip a pull request, the timeouts and `concurrency` go in the
shared file, so they can change without touching the repositories.
`concurrency` must be in only one of the two: the same group in both would make
the run cancel itself or wait for itself.

### Defaults in the shared workflow

The defaults for `model` (`opus`), `subagent_model` (empty) and `effort`
(`high`) become the input defaults. The playbook passes an option only if the
repository's merged configuration contains it, and passes `null` as an empty
string, which means "leave it to the action or the plugin", as it does today.
The filter therefore keeps the list of allowed keys but no longer fills in
values for these three.

Alternative: always pass all three. Simpler, but a new default model would need
a pull request per repository again.

A key in `env:` cannot be left out conditionally. A step writes the
variables for `subagent_model` and `effort` to `GITHUB_ENV`, only when the input
is not empty. It reads the inputs through `env:`, never by expanding them inside
the script. `--model` is added to `claude_args` by an expression under the same
condition.

### Permissions and secrets

The called workflow can only reduce the caller's token. The caller sets
`permissions: {}` for the workflow and grants the calling job `contents: read`,
`issues: read` and `pull-requests: write`. The `review` job reduces that to
read-only and the `post` job to `pull-requests: write`, as today.
`CLAUDE_CODE_OAUTH_TOKEN` is passed by name. It is not declared as required:
pull requests from forks and Dependabot don't get it, and their review has to be
skipped, not to fail. zizmor
reports `secrets: inherit`, and it would hand over the other secrets too, such as
the Android signing keys.

### Lint exception on the line

`# zizmor: ignore[unpinned-uses]` goes at the end of the `uses:` line of the
caller. It arrives with the file and covers only that line. A policy in a
`zizmor.yml` would be one more file to manage in every repository.

### Renovate rule per repository

Each affected repository gets a package rule that turns off updates for
`drehtuer/ansible-github`. It matches the package, not a file, so it also covers
the later workflows. For this pilot, the seven repositories that already exclude
`claude-review.yml` can stay as they are.

The nine that need it: `ansible-drehtuer`, `ansible-homeassistant`,
`ansible-pihole`, `ansible-workstation`, `drehtuer`, `GardenWateringSystem`,
`NextAuthApp`, `NextLetter` and `NextRssApp`. `NextTimeTrackerApp` does not pin
digests.

In this repository, Renovate's default file patterns cover the shared file, so
its action pins are updated there directly.

## Risks / Trade-offs

- [A bad merge breaks reviews everywhere at once] → The pull request here runs
  its own version first. A revert fixes all repositories. The review is not
  required, so merges are never blocked.
- [Whoever can write to `main` here controls code that receives the Claude
  token of every repository] → No new trust boundary: the playbook already
  writes the workflows. `main` requires a pull request.
- [Reviews stop if this repository is renamed, archived or made private] →
  Documented in the README.
- [Renovate and the playbook undo each other's change] → Add the Renovate rule
  before the caller reaches the repository.
- [A full playbook run during the pilot rolls the caller out everywhere] →
  Until the pilot has passed, only run with `github_only`.
- [The review action behaves differently in a called workflow] → The `github`
  context is the caller's, so no difference is expected. The pilot confirms it.
- [The check gets a new name, expected to be `claude-review / review`] →
  Irrelevant here, but the later required workflows need it. The pilot records
  the exact name.

## Migration Plan

1. Merge the shared workflow, the template and this repository's caller. The
   pull request itself exercises the local path.
2. Add the Renovate rules.
3. Pilot in `BuildContainers`: public, protected, and already excluded in
   Renovate. Its caller pull request is reviewed through `@main`.
4. Roll out to the remaining repositories.

As always, run a fresh `--check` right before each apply.

**Rollback:** revert the change here and run the playbook, which restores the
full copies. While callers exist, `shared-claude-review.yml` has to stay on
`main`, so remove it only after that run's pull requests are merged.
