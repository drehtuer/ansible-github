# Tasks

## 1. Shared workflow and caller

- [x] 1.1 Check the private repositories' `claude_review` options in `vault.yml` and verify that each one can be expressed with the four options; do not write their names into the repository
- [x] 1.2 Add `.github/workflows/shared-claude-review.yml` with the jobs of the current template, the inputs `model`, `subagent_model` and `effort` with their defaults, and the secret; verify that actionlint and zizmor pass and that a diff against the old rendered file shows only the intended changes
- [x] 1.3 Change the `claude_review` handling in `filter_plugins/github.py` so that options that are not set stay unset, and verify with rendered examples for `{}`, `effort: xhigh`, `model: null`, an unknown key and an invalid effort
- [x] 1.4 Replace `claude-review.yml.j2` with the caller (local path for `ansible-github`, `@main` otherwise) and verify that both variants pass actionlint, zizmor and yamllint at 80 columns
- [x] 1.5 Replace this repository's `claude-review.yml` with the rendered caller and verify that `ansible-playbook github.yml --check -e github_only=ansible-github -e github_only_files=claude-review` would write exactly that content
- [x] 1.6 Update the comments in `group_vars/all/standard.yml` and the README (layout, Claude review, Renovate note, what depends on this repository) and verify that no text still describes a full copy per repository
- [ ] 1.7 Open the pull request and verify that its review runs from the local path, with a read-only token in the `review` job and the cost section in the description
- [ ] 1.8 Verify on that pull request that a second push cancels a running review and that a draft is skipped

## 2. Renovate

- [ ] 2.1 Add the rule for `drehtuer/ansible-github` to the nine repositories listed in design.md and verify each file with `renovate-config-validator`
- [ ] 2.2 Check the private repositories for `helpers:pinGitHubActionDigests`, add the rule where needed, and verify in the same way

## 3. Pilot

- [ ] 3.1 After the pull request from group 1 is merged, run `--check` and then apply with `-e github_only=BuildContainers -e github_only_files=claude-review`; verify that the caller pull request passes its checks and is reviewed through `@main`
- [ ] 3.2 Open a test pull request in `BuildContainers` with a deliberate mistake and verify one review with inline comments and an updated cost section; push a fix, verify the finding is not reported again, then close the pull request
- [ ] 3.3 Record in design.md the exact check name GitHub reports, for the later required workflows, and verify it against the checks API

## 4. Rollout

- [ ] 4.1 Run a fresh `--check` with `-e github_only_files=claude-review`, then apply, and verify that only `claude-review.yml` changes are listed
- [ ] 4.2 Merge the pull requests and verify that another `--check` with the same filter reports no differences
- [ ] 4.3 Verify that the next change to the shared workflow reaches a review in another repository without a commit there

## Workflow follow-up

- Archive the change once the rollout is verified.
- Propose the next workflow, `docs-check`, using the recorded check name.
