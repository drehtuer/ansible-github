# Spec Delta

## Purpose

Lets managed repositories run workflows whose logic is kept once, in this
repository, so that a change reaches all of them without a pull request in each.

## ADDED Requirements

### Requirement: Review logic is kept once
The Claude review workflow file in a managed repository SHALL contain only its
triggers, permissions, secrets, options and the reference to the shared
workflow. The steps, action versions and prompts SHALL exist only in this
repository.

#### Scenario: Repository with the Claude review
- **WHEN** the playbook has been applied to a repository with `claude_review` set to a dict
- **THEN** its `.github/workflows/claude-review.yml` calls the shared workflow and defines no steps of its own

### Requirement: Changes take effect on merge
Managed repositories SHALL reference the shared workflow at the `main` branch of
this repository, so that a merged change applies to their next run.

#### Scenario: Shared workflow is changed
- **WHEN** a change to the shared review workflow is merged into `main` here
- **THEN** the next review in another repository uses it, with no commit in that repository and no playbook run

#### Scenario: Bad change is reverted
- **WHEN** a merged change is reverted on `main`
- **THEN** the next review in every repository uses the previous behavior

### Requirement: Changes are tested before they are merged
This repository SHALL run the version of the shared workflow that a pull request
contains, not the one on `main`.

#### Scenario: Pull request changes the shared workflow
- **WHEN** a pull request here that qualifies for a review changes the shared review workflow
- **THEN** the review of that pull request runs with the changed version

### Requirement: Repository options are kept
The settings `branches`, `model`, `subagent_model` and `effort` of
`claude_review` SHALL keep their meaning. A repository's workflow file SHALL
name `model`, `subagent_model` or `effort` only when its configuration sets it.

#### Scenario: No options set
- **WHEN** a repository has `claude_review: {}`
- **THEN** pull requests into its default branch are reviewed with the shared defaults, and its file names no model or effort

#### Scenario: Shared default changes
- **WHEN** the default model is changed in the shared workflow
- **THEN** repositories that set no model use the new one without a change to their file

#### Scenario: Option set
- **WHEN** a repository sets `effort: xhigh`
- **THEN** its reviews and their subagents run with that effort

#### Scenario: Option set to null
- **WHEN** a repository sets `model: null`
- **THEN** its reviews use the default model of the review action, not the shared default

### Requirement: Least privilege
A calling workflow SHALL grant only the permissions the shared workflow needs
and SHALL pass only the secrets it uses, by name. The job that runs Claude SHALL
have no write access.

#### Scenario: Review runs
- **WHEN** a review runs in a managed repository
- **THEN** the job that runs Claude has a read-only token, and only the job that posts the result can write to the pull request

#### Scenario: Repository has other secrets
- **WHEN** the calling repository has secrets the review does not use
- **THEN** they are not passed to the shared workflow

### Requirement: Review behavior is preserved
Moving to the shared workflow SHALL NOT change which pull requests are reviewed,
what is posted, or the cost section in the pull request description.

#### Scenario: Findings
- **WHEN** a review finds issues
- **THEN** they are posted as one pull request review by `github-actions[bot]`, and the cost section is updated

#### Scenario: No findings
- **WHEN** a review finds no issues and has no questions
- **THEN** no review is posted, and the cost section is updated

#### Scenario: Pull request that is not reviewed
- **WHEN** a pull request is a draft, comes from a fork or a bot, or its author is neither the owner nor a collaborator
- **THEN** the review is skipped, not failed

#### Scenario: New push during a review
- **WHEN** a commit is pushed while the pull request's previous review is running
- **THEN** the previous review is cancelled

#### Scenario: Pull request open across the switch
- **WHEN** a pull request has reviews and a cost section from the old workflow
- **THEN** the next review reads those findings and adds its cost to the same section

### Requirement: Branch reference passes the checks
The reference to the `main` branch SHALL pass the workflow linters of the
managed repositories, without relaxing commit pinning for any other action.

#### Scenario: Linters run on the calling workflow
- **WHEN** actionlint, zizmor or yamllint checks a repository with the calling workflow
- **THEN** none of them reports it

#### Scenario: Another unpinned action
- **WHEN** a workflow references any other action by branch or tag
- **THEN** zizmor still reports it
