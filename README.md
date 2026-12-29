# ansible-github

Manages the configuration of all my GitHub repositories with Ansible, so every
repo has the same settings and new repos can be created with one entry.
There is no state: every run compares GitHub with the config and fixes the
differences.

## Layout

| File | Purpose |
| --- | --- |
| `group_vars/all/standard.yml` | **The standard configuration.** Every default and every available setting lives here. |
| `group_vars/all/repos.yml` | **The list of public repositories** and the **profiles**. One entry per repo, with only the settings that differ from the standard. |
| `group_vars/all/vault.yml` | The private repositories. **Encrypted** with `ansible-vault`, so their names stay private. |
| `group_vars/all/vault_claude.yml` | The Claude Code OAuth token for the Claude review. **Encrypted.** |
| `group_vars/all/vault_android.yml` | The common [Android signing keys](#android-signing-keys). **Encrypted.** |
| `roles/github_repo/tasks/` | What a "standard repo" is made of: settings, topics, Dependabot, immutable releases, Pages, rulesets, Claude review, prek, betterleaks, SonarQube Cloud, Android signing keys. |
| `.github/workflows/shared-*.yml` | Workflows the other repositories call at `@main`, so far the [Claude review](#automated-claude-review). |
| `roles/github_repo/templates/` | Files the playbook keeps in repos (the Claude review, prek, betterleaks, docs-check, sonar and dependency-review workflows) and, in `lint/`, the [linter configuration](#linter-configuration). |
| `roles/github_repo/files/skills/` | The [OpenSpec skills](#openspec-skills) and the [lock-resource skill](#lock-resource-skill) the playbook keeps in repos. |
| `roles/github_profile_readme/` | Writes the repository table (badges for latest release, open issues, PRs and their check status, build status) into the profile README (`<owner>/<owner>`). |
| `filter_plugins/github.py` | Merging and validating settings, comparing them with GitHub. |
| `github.yml` | The playbook. |
| `scripts/keepass_sync.py` | Keeps a copy of every secret in [KeePass](#keepass). |
| `pyproject.toml`, `uv.lock` | The toolchain (ansible-core), installed with `uv sync`. |

## Usage

Needs ansible-core 2.22 (Python 3.13 or newer), pinned in `pyproject.toml` / `uv.lock`, and a GitHub
token with the `repo` scope, taken from `GITHUB_TOKEN` or else from
`gh auth token`. Repos with Claude review also need the `workflow` scope
(`gh auth refresh -s workflow`) and the `gh` CLI.

```sh
uv sync                                # install the locked ansible-core into .venv
source .venv/bin/activate
ansible-playbook github.yml --check    # show differences, change nothing
ansible-playbook github.yml            # apply
ansible-playbook github.yml -e github_only=ShotgunApp,NextRssApp
ansible-playbook github.yml -e github_only_files=claude-review  # only that change
ansible-playbook github.yml --tags repos    # only repository settings
ansible-playbook github.yml --tags readme   # only the profile README
```

`--check` is the drift report: every repo whose configuration differs from
the standard is listed with each difference (`setting: current -> desired`).
`github_only_files` limits a run to the changes with those names (comma
separated, the name before the colon in the report, such as `claude-review`
or `prek`): everything else is neither changed nor reported, so one workflow
can be rolled out on its own.
The vault password is read from `vault/secret` (gitignored). Without it
the vault files can't be decrypted; a copy is in [KeePass](#keepass).

### Devcontainer

`.devcontainer/devcontainer.json` has everything the playbook needs, in the
shared `ansible` image from
[BuildContainers](https://github.com/drehtuer/BuildContainers) plus
`keepassxc-cli`. Open the folder in it with VS Code (*Reopen in Container*) or with the
[devcontainer CLI](https://github.com/devcontainers/cli); `uv sync` has already
run then, and `ansible-playbook` is on the `PATH`.

From the host it uses `~/.gitconfig`, `~/.ssh` and the `gh` login in
`~/.config/gh` (all read-only; all three must exist), and `GITHUB_TOKEN` if it
is set. The vault password is `vault/secret` in the repo folder, as on the
host. The [KeePass](#keepass) folder is mounted read-write. The container has
its own virtual environment, so the host's `.venv` is left alone.

### KeePass

The vault password and the decrypted content of every vault file are also in a
KeePass database outside the repository, `ansible-github.kdbx`. The vault files
stay the source: Ansible never reads KeePass, and the copy only goes one way.

`~/.keepass-ansible-github` on the host is a link to the folder with the
database, best a synced one of its own. `.devcontainer/keepass-dir.sh` makes
the link before the container starts, from `KEEPASS_GITHUB_DIR`. Setting that
once is enough:

```sh
KEEPASS_GITHUB_DIR=<folder> devcontainer up --workspace-folder .
```

Without it the folder is empty, and everything but the sync works. In the
devcontainer:

```sh
python scripts/keepass_sync.py --create  # once: create the database and fill it
python scripts/keepass_sync.py           # list what is missing or differs
python scripts/keepass_sync.py --apply   # write it
```

It asks for the database's master password. **Run it with `--apply` after every
change to a vault file or the vault password**, with KeePass closed on all
devices, or one of them may save its old copy over the new one. Entries are
never deleted, and only their paths are printed.

| In the repository | In KeePass |
| --- | --- |
| `vault/secret` | password of the entry `encryption/ansible-vault` |
| `group_vars/all/vault_android.yml` (and every other vault file) | attachment of the entry `group_vars/all/vault_android.yml` |

A keystore in `vault_android.yml` is base64: `base64 -d` turns the value of
`keystore_base64` back into the `.p12` file.

## Creating a new repository

Add an entry to `github_repos` in `group_vars/all/repos.yml` (or, for a private
repo, to `github_private_repos` via `ansible-vault edit group_vars/all/vault.yml`)
and run the playbook:

```yaml
my-new-repo:
  description: What it does
  topics: [android, ai-coding]
```

That's it — it gets the standard settings. Creation-only options:
`gitignore_template`, `license_template`, `auto_init` (default `false`, see
below) and `template: {owner: ..., repository: ...}`.

### Seed files

Every repository has a `README.adoc` and a `SECURITY.md`
(`seed_files: true`, the list is `github_seed_files` in
`roles/github_repo/defaults/main.yml`). A missing one is created, and never
changed afterwards: the repository owns its content.

- **A new repository** gets an empty `README.adoc` and
  the default `SECURITY.md` as its first commit, straight to the default
  branch, before its ruleset requires pull requests. That is why `auto_init`
  defaults to `false`: it would add GitHub's `README.md`.
- **An existing repository** gets a pull request per missing file (or a
  commit, where the default branch is unprotected).
- **`README.adoc` next to a `README.md`** is not created: the run reports it,
  and the README is converted by hand (`kramdoc README.md` is a start). The
  profile repository keeps its `README.md`, the only name GitHub shows there.
- **`SECURITY.md`** in `.github/` or `docs/` counts too; GitHub reads all
  three. The default
  ([template](roles/github_repo/templates/SECURITY.md.j2)) points public
  repositories to GitHub's private vulnerability reporting, which
  `private_vulnerability_reporting: true` switches on.

`seed_files: false` leaves the files alone; a new repository then needs
`auto_init: true`, or it starts out empty.

## The standard

| Area | Default |
| --- | --- |
| Visibility | public |
| Features | issues, pull requests and Actions on; wiki, projects, discussions, sponsorships off |
| Who may open PRs | collaborators only; workflows from forks need approval (public) ([why](#who-may-open-pull-requests)) |
| Merging | merge commit + rebase allowed, squash off; auto-merge on; always suggest updating PR branches; delete head branch on merge |
| Commit messages | PR title + PR body |
| Security | Dependabot alerts + security updates; secret scanning + push protection, private vulnerability reporting, CodeQL default setup, dependency review (public) |
| Files | `README.adoc`, `SECURITY.md` created when missing ([seed files](#seed-files)); the [linter configuration](#linter-configuration), the [OpenSpec skills](#openspec-skills) and the [lock-resource skill](#lock-resource-skill) kept up to date |
| Devcontainer | required; a missing one is [reported](#devcontainers) |
| Releases | immutable releases on |
| GitHub Pages | built by GitHub Actions (public repos only) |
| Default branch ruleset `main` | PR required (0 approvals, stale approvals dismissed on new commits, conversations must be resolved, extra approval for unattributed changes); the checks of the managed workflows (`prek`, `betterleaks`, `docs-check`, `dependency-review`) must pass; force pushes blocked; deletion blocked; merge methods follow the repo's merge settings |
| Tag ruleset `releases` | tags matching `v*` can't be deleted or force-pushed |

## Profiles and overrides

Settings are merged in this order: **standard → profiles (in listed order) →
the repo's own entry**. Dicts merge key by key; lists and plain values replace.
Unknown keys are an error, so typos fail the run instead of being ignored.

A profile is a named set of settings in `github_profiles` that applies to only
some repos:

```yaml
github_profiles:
  homepage:              # homepage points to the repo's Pages site
    homepage: "https://{{ github_owner }}.github.io/{{ repo_name }}/"
  codeql:                # merges must pass CodeQL + code quality
    branch_protection:
      extra_rules: [...]

github_repos:
  ShotgunApp:
    profiles: [homepage, codeql]
    branch_protection:
      required_status_checks: [Build, Unit tests, Static analysis]
```

Any setting from the standard can be overridden in a profile or a repo, e.g.
`has_wiki: true`, `allow_squash_merge: true`, `tag_protection: {enabled: false}`.
`branch_protection.extra_rules` takes raw [ruleset rules](https://docs.github.com/en/rest/repos/rules)
as the GitHub API returns them, so any rule type can be used.

### Required checks

A pull request into the default branch can only be merged once the checks
of the managed workflows have passed: `prek` while `prek` is on,
`betterleaks` while `betterleaks` is on, `docs-check` while `docs_check` is
on, `dependency-review` while `dependency_review` is on. They are added to
`branch_protection.required_status_checks` by themselves and must be
reported by GitHub Actions, so a commit status from anything else (a token
in a script) doesn't satisfy them. `branch_protection.require_managed_checks:
false` leaves them out, e.g. for a repo whose checks are being repaired.

A check is required only once its workflow file is on the default branch.
Where the default branch takes changes through pull requests, a run that
adds a workflow opens a pull request for it; the run after that pull
request is merged makes its check required. Requiring it at once would
deadlock: each of the run's file pull requests would wait for checks that
only the others bring.
The Claude review is never required: it costs tokens and can fail for
reasons that have nothing to do with the change.

Like the rest of the ruleset this needs a public repo on GitHub Free:
private repos get the workflows, but nothing blocks a merge there.

GitHub Pages: every public repo gets an Actions-based site (`pages: {}`). A site
stays empty until the repo has a workflow that deploys it
(`actions/upload-pages-artifact` + `actions/deploy-pages`). Per repo:
`pages: {build_type: legacy, source_branch: main, source_path: /}` for a
branch-based site (the branch has to exist; it works without Actions), `pages: false` to remove it, `pages: null` to leave it
unmanaged. Private repos are never given a site.

A site deployed by a workflow that runs for a tag (e.g. on release) needs
`pages: {deploy_tags: ["v*"]}`: GitHub only lets the default branch deploy
to the `github-pages` environment, and rejects runs for tags. The listed
patterns are added as tag policies to that environment (and tag policies not
listed are removed); its branch policies are left alone. Default `null`: the
environment isn't touched.

## Mirrors

The profile `mirror` is for a repository whose home is Forgejo, which pushes a
copy to GitHub. It switches off issues, pull requests, Actions, CodeQL and
Dependabot's security updates, removes both rulesets, and sets Pages to the
branch `gh-pages`. The playbook writes no file into such a repository, because
the next push would remove it.

To turn a repository into a mirror:

1. Merge or close its open pull requests, and remove its settings that manage
   files from its entry, above all `lint` and profiles that set it.
2. Add the profile, with `pages: null` for now. `gh-pages` only arrives with
   the first push, and until then the site stays as it is:

   ```yaml
   my-repo:
     profiles: [homepage, mirror]
     pages: null
   ```

3. Run the playbook for it (`-e github_only=my-repo`), `--check` first.
4. Set up the mirror in ansible-forgejo, which makes the first push.
5. Remove `pages: null` and run the playbook again.

By hand: remove the Renovate app from the repository, and delete the Actions
secrets it no longer needs.

## Automated Claude review

Repos with the `claude-review` profile get an automated review by Claude
([claude-code-action](https://github.com/anthropics/claude-code-action) with the
`code-review` plugin) on every pull request, posted as one pull request
review:

```yaml
github_repos:
  ShotgunApp:
    profiles: [homepage, codeql, claude-review]
```

The playbook keeps two things in each such repo:

- **`.github/workflows/claude-review.yml`**, rendered from
  `roles/github_repo/templates/claude-review.yml.j2`. It only calls the
  [shared workflow](#the-shared-workflow). Where the default branch
  ruleset requires pull requests, the playbook can't push to it, so it commits
  to the branch `ansible-github/claude-review` and opens a pull request. Merge it
  to finish. Until then, every run lists it as a difference. Unprotected default
  branches get a direct commit.
- **The Actions secret `CLAUDE_CODE_OAUTH_TOKEN`**, set from
  `github_claude_code_oauth_token` (in `group_vars/all/vault_claude.yml`) when it
  is missing. Reviews are billed to the Claude subscription of whoever created
  the token, and they count toward its usage limits.

The token comes from `claude setup-token` and is valid for a year. `--check`
reports secrets older than 330 days (`github_claude_token_warn_days`). GitHub
never returns secret values, so an existing secret can't be compared. To renew:

```sh
claude setup-token                                   # prints a new token
ansible-vault edit group_vars/all/vault_claude.yml  # replace the token
python scripts/keepass_sync.py --apply              # in the devcontainer
ansible-playbook github.yml --tags repos -e github_rotate_secrets=true
```

### The shared workflow

The review itself is `.github/workflows/shared-claude-review.yml` in this
repository. The other repositories call it at `@main`, so a change merged here
applies to their next review, without a playbook run or a pull request there. A
revert works the same way. The playbook only has to run when the caller changes:
its triggers, permissions, secret or options.

This repository calls it by path instead, so a pull request that changes the
review is reviewed with the changed version.

- **Keep the file where it is, and this repository public.** Every review
  depends on both.
- **Renovate must leave the reference alone.** With
  `helpers:pinGitHubActionDigests` it would replace `@main` by a commit, which
  the next run would revert. Such a repository needs this rule in its Renovate
  configuration, which the playbook doesn't manage:

  ```json
  {"matchPackageNames": ["drehtuer/ansible-github"], "enabled": false}
  ```

- zizmor wants every action pinned by commit. The caller has an exception on
  that one line.

### Options

`claude_review: {branches: [main, "release/**"], model: ...,
subagent_model: ..., effort: ...}`. `branches` are the pull request *target*
branches (default: the default branch). `model` (default `opus`, Opus 5.5)
runs the review. `subagent_model` (default `null`) is forced, through
`CLAUDE_CODE_SUBAGENT_MODEL_FORCE`, on every subagent the code-review plugin
starts; left `null`, the plugin picks Haiku, Sonnet and Opus itself, which
is cheaper and gives a view from other models than the one that wrote the
code. `effort` (default `high`; `low`, `medium`, `high`, `xhigh` or `max`) is
set with `CLAUDE_CODE_EFFORT_LEVEL`, which applies to the subagents too.
The defaults of the last three are the inputs of the shared workflow; change
them there. The caller names only the options a repository sets itself.
`null` for `model` or `effort` falls back to the action's default model
(Opus 5.5) or the model's default effort (`medium`).

### What a review does

**Token usage.** After the review, a step reads the result message of the
run log (`execution_file`) and writes the tokens per model, subagents
included, to the job summary. The posted review ends with the same table in
a collapsed *Token usage* section, with the cost the tokens would have at
API prices; the run itself counts against the token owner's subscription.
The next review reads earlier reviews back without that section.

**Cost per pull request.** The `post` job also keeps a section at the end of
the pull request description up to date: one line with the sum over every
review run on the pull request (API price equivalent, tokens, number of
runs), and, collapsed, the tokens per model and the cost of each run by
commit. The runs are stored as JSON in an HTML comment inside the section;
everything around the section is left alone. A re-run of the same workflow
run replaces its entry instead of adding to it. The code-review plugin
reads the description, so the review sees this section too.

The section also shows the implementation cost: the sum of the
`Claude-Cost: $1.23 (4,567,890 tokens)` trailers of the pull request's
commits, and how many commits have one. The workflow does not write these
trailers. A local Claude Code hook (`claude-commit-cost`, a PostToolUse hook
on Bash) adds one to each commit an agent session makes, with the tokens that
session used since its previous commit, priced at API list prices. Commits
without a trailer (made by hand, or before the hook) count as zero.

The workflow file only lives on the default branch, so another target
branch must contain it too. `claude_review: false` removes the workflow file
(the secret is kept).

Who may open a pull request, and so start the review, is set by the standard:
see [Who may open pull requests](#who-may-open-pull-requests).

**One notification when there are findings, none when there are none.** Claude
posts nothing itself: the `review` job runs the plugin without `--comment`,
with a read-only token, and returns the issues that survived validation and
any open questions for the author as structured output (`--json-schema`). The
`post` job, the only one with write access, turns them into a single review:
the issues as inline comments, the questions in its body. A clean review posts
nothing, so it sends no mail. Should GitHub reject an inline comment (a line
outside the diff), the issues go into the review body instead, still as one
review. Every push is checked: the prompt overrides the plugin's habit of
stopping on a pull request it has already commented on. The plugin's first
step, a Haiku agent, may still end the review early when it finds the change
trivial and obviously correct (a typo, a wording fix, a bare version bump),
which saves the deeper phases; it does not stop while earlier reviews have
reported issues. The review gets the earlier reviews of the pull request
(only those posted by `github-actions[bot]`) and reports each of their issues
again while the current head still has it, so a push that should fix a
finding shows whether it did, and is itself checked for new problems. A failed run still
sends GitHub Actions' failure mail, which is set in your notification
settings, not here.

The review uses the workflow's `GITHUB_TOKEN`, so comments come from
`github-actions[bot]` and the Claude GitHub App is not needed. It is skipped for
drafts, for fork PRs (they get no secrets), for bot PRs (Renovate,
Dependabot) and for authors who are neither the owner nor a collaborator; the
action checks write access on its own as well. Comments are the one thing
anybody can still add to a public pull request, and the review reads them, so
the workflow sets `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB: "1"`: the commands Claude
runs don't see the Claude token or the runner's secrets, so a prompt hidden in
a comment cannot send them anywhere. A new push cancels the review still running for the previous
one.

## Android signing keys

All Android apps are signed with the same two keys, one for releases and one
for debug builds. They are kept in `group_vars/all/vault_android.yml`, and
repos with `android_signing: true` (part of the `android` profile) get them as
Actions secrets:

| Secret | Content |
| --- | --- |
| `ANDROID_RELEASE_KEYSTORE_BASE64`, `ANDROID_DEBUG_KEYSTORE_BASE64` | the PKCS12 keystore |
| `ANDROID_RELEASE_KEYSTORE_PASSWORD`, `ANDROID_DEBUG_KEYSTORE_PASSWORD` | its password, which is the key's password too |
| `ANDROID_RELEASE_KEY_ALIAS`, `ANDROID_DEBUG_KEY_ALIAS` | the key's alias |

SHA-256 of the certificates, as `apksigner verify --print-certs` prints them:

- release: `40b98c02f1422ae9dacdb673c16933b4c4e38e342f673867cc3a6ea21f967fa5`
- debug: `a702fff1c8c92185be6f5f69ea0429d13d434be9f1fd6ac22d06691821feefea`

A secret is set when it is missing. GitHub never returns its value, so after
changing the vault file [update KeePass](#keepass) and write them again:

```sh
ansible-playbook github.yml --tags repos -e github_only_files=android-signing -e github_rotate_secrets=true
```

The playbook only sets the secrets. Using them is up to each app's build.

**Don't lose or replace the release key.** Android only installs an update
signed with the key of the installed version. The vault file (with the
vault password) and [KeePass](#keepass) have its only copies. The encrypted
file is public, so the password has to stay long and random; should it leak, a new password doesn't help,
because the old file stays in the git history. Everyone who can push to one
of the apps can read the key that signs all of them.

### Moving a released app to the common key

ShotgunApp, dInfinityApp, NextGalleryApp, NextAlarmApp and NextPodApp have
releases signed with a key of their own. For installed copies to accept the
common key, the APK has to carry a *lineage*, in which the old key vouches for
the new one. The lineage is not secret (it is part of every APK) and belongs
in the app's repo. It is made once, with the app's old keystore:

```sh
apksigner rotate --out signing.lineage \
  --old-signer --ks old.keystore \
  --new-signer --ks release.p12
```

The Android Gradle plugin can't use a lineage, so the release workflow signs
the APK with `apksigner` after the build. An app with minSdk 33 or later needs
only the common key:

```sh
apksigner sign --ks release.p12 --lineage signing.lineage \
  --v1-signing-enabled false --v2-signing-enabled false app.apk
```

An app with a lower minSdk (ShotgunApp) needs its old key as well, for good:
Android 12L and older get the APK with the old signature, Android 13 and later
with the common one.

```sh
apksigner sign --ks old.keystore --next-signer --ks release.p12 \
  --lineage signing.lineage app.apk
```

Keep the lineage in every later release, or copies that skipped the first one
can't update. The app's old secrets (`RELEASE_*`, `SIGNING_*`, `NEXTPOD_*`)
are not touched by the playbook; delete them once the app no longer uses them,
but keep the old keystore. Before the first release, install the new APK over
the last published one on a device. Debug builds have no lineage: uninstall
the old one once.

## Who may open pull requests

A workflow in a pull request runs the pull request's version of the
workflow. Whoever can open one can change what CI runs, and with secrets in
reach (the Claude token, the Android signing keys) that is what has to be limited. The standard does it
in three places:

- `pull_request_creation_policy: collaborators_only` (GitHub's "Pull requests:
  collaborators only"): only people invited to the repo can open a pull
  request. Everyone else can still read, comment and open issues. Dependabot
  counts as a collaborator. `all` lets anyone open one; `null` leaves the
  setting alone.
- `fork_pr_approval: all_external_contributors`: should the policy ever be
  relaxed, a workflow from a fork only runs after you approve it. Fork pull
  requests get no secrets either way. Other values: `first_time_contributors`
  (GitHub's default), `first_time_contributors_new_to_github`, or `null` to
  leave it unmanaged. Public repos only.
- The [Claude review](#automated-claude-review) runs only for the owner and
  collaborators, and keeps its token out of the commands Claude runs.

Write access is still the boundary: a collaborator who can push a branch can
change a workflow and read a secret. Invite only people you would give the
token to.

## Devcontainers

Every repository has a devcontainer, so it says itself what is needed to build
it. The run lists each repo without one:

```text
devcontainer: .devcontainer/devcontainer.json missing; add it by hand
```

The playbook doesn't create the file, because its content depends on what the
repo builds; the images of
[BuildContainers](https://github.com/drehtuer/BuildContainers) are the base.
`.devcontainer.json` and `.devcontainer/<name>/devcontainer.json` count too.
Repos that build nothing, such as the profile README, set
`devcontainer: false`. To see only this check:

```sh
ansible-playbook github.yml --check --tags repos -e github_only_files=devcontainer
```

## Linter configuration

The linters and analyzers use the same rules and one code style everywhere.
The files come from `roles/github_repo/templates/lint/` and are overwritten
as a whole, so a repo's own settings belong in its entry here, not in the file:

| `lint` key | File | Turned on by |
| --- | --- | --- |
| `editorconfig` | `.editorconfig` (also configures ktlint) | the standard |
| `pre_commit` | `.pre-commit-config.yaml` | `prek`, `android` or the repo's entry |
| `detekt` | `config/detekt/detekt.yml` | `android` |
| `yamllint`, `ansible_lint` | `.yamllint`, `.ansible-lint` | `ansible` |
| `ruff` | `ruff.toml` | `ansible` or the repo's entry |
| `markdownlint` | `.markdownlint-cli2.jsonc` | per repo |

`null` leaves a file alone, `{}` keeps it as templated. The options (excludes,
extra hooks, extra rules) are listed in `group_vars/all/standard.yml`.
`lint.obsolete` lists files the shared ones replace; they are removed.

The style: LF, UTF-8, 4 spaces (2 for YAML, JSON, TOML, Markdown and web
files). Kotlin has 120 columns and ktlint's `android_studio` style; Python has
100 columns and double quotes.

All files of a repo arrive in one pull request, from the branch
`ansible-github/lint-config`. If its checks fail, push the fixes to that branch:
the playbook leaves an open pull request alone while its files are as wanted.
Merge it before the one that adds the prek workflow, which needs the config.

What stays in the repos:

- **Tool versions, Android Lint options and running ktlint and detekt** are
  part of the Gradle build. It must not load `detekt-formatting`: ktlint alone
  decides formatting.
- **Baselines** (`detekt-baseline.xml`, `ktlint-baseline.xml`) list that repo's
  old findings.
- **`[tool.ruff]` in `pyproject.toml`** is ignored next to `ruff.toml` and
  should be deleted.
- **Renovate's `pre-commit` manager** should be off there. The hook versions
  are updated in the template here; the next run would revert others.

## Repository hygiene with prek

Repos with the `prek` profile get `.github/workflows/prek.yml`, rendered from
`roles/github_repo/templates/prek.yml.j2`. It runs
[prek](https://prek.j178.dev) over the [shared](#linter-configuration) `.pre-commit-config.yaml`
on every pull request and every push to the default branch: whitespace and
line endings, merge-conflict markers, private keys, executable bits, and file
syntax. `no-commit-to-branch` is skipped there, because it guards local
commits and would fail every push to `main`.

Every repo's config also has two hooks for its workflows, pinned by commit
(`rev: <sha>  # frozen: vX.Y.Z`, which Renovate keeps current in the
template):
[actionlint](https://github.com/rhysd/actionlint) for syntax, expressions
and the shell in `run:` blocks, and [zizmor](https://docs.zizmor.sh) for
security: unpinned actions, template injection, credentials left in `.git`,
cache poisoning. The templates here pass both, so the managed workflows
never fail them. ansible-workstation runs the same two tools from
`invoke lint`.

```yaml
github_repos:
  ShotgunApp:
    profiles: [homepage, codeql, claude-review, prek]
```

The profile also brings the config, with the repo's own excludes and hooks from
`lint.pre_commit`. `prek: {skip: [<hook>, ...]}` leaves hooks out in CI that
another workflow already runs. The workflow file is written like the Claude review workflow:
a direct commit to an unprotected default branch, otherwise a pull request
from `ansible-github/prek`.

`prek: false` removes the workflow. ansible-workstation uses it: it runs prek
from `invoke lint`, which its CI already calls, and its rules allow no CI-only
command.

## Secret scanning with betterleaks

Every repo gets `.github/workflows/betterleaks.yml`, rendered from
`roles/github_repo/templates/betterleaks.yml.j2` (standard
`betterleaks: {}`). It scans with
[Betterleaks](https://github.com/betterleaks/betterleaks), the successor of
gitleaks:

- **A pull request** commit by commit (`base..head`), **a push to `main`**
  the commits it adds, so a finding names the change that brought it. Old
  findings in the history don't block new pull requests.
- **A manual run** (*Run workflow*) scans the whole history.
- Findings are redacted in the log.

What counts as a finding is up to the repo: `.betterleaks.toml` (or
`.gitleaks.toml`) for rules and filters, `.betterleaksignore` for the
fingerprints of accepted secret values, `betterleaks:allow` on a line.
Betterleaks loads neither file on its own, so the workflow passes them with
`--config` and `--ignore-file`. Since betterleaks v2 a config with v1
fields such as `allowlists` or `entropy` fails the scan (see the
[migration guide](https://github.com/betterleaks/betterleaks/blob/main/docs/v2_migration.md)),
and ignore entries are SHA-256 digests of the secret value
(`printf '%s' "$SECRET" | betterleaks fingerprint`), not the old
`commit:file:rule:line` fingerprints. Locally the BuildContainers images
have the same binary: `betterleaks git . --revision origin/main..HEAD
--redact`. Don't add `-v`: since v2 it validates the findings with their
providers instead of printing more.

`betterleaks: false` removes the workflow. ansible-workstation uses it, for the
same reason as `prek: false`.

## Documentation checks

The documentation is AsciiDoc, the requirements and decisions are
[OpenSpec](https://github.com/Fission-AI/OpenSpec) under `openspec/`. Every
repo gets `.github/workflows/docs-check.yml`, rendered from
`roles/github_repo/templates/docs-check.yml.j2` (standard `docs_check: {}`).
It runs in the BuildContainers `docs` image, pinned by digest, on every pull
request and push to `main`:

- **AsciiDoc**: every file matched by `docs_check.asciidoc` (git pathspecs,
  default `[":(glob)*.adoc"]`: the top-level ones such as `README.adoc`)
  renders with `asciidoctor --failure-level WARN`, so a broken include, a
  missing attribute or a malformed table fails the job.
- **OpenSpec**: `openspec validate --all --strict` when the repo has an
  `openspec/` directory.

Antora pages are not rendered on their own, because they need the site's
attributes and xrefs. A repo that builds a site keeps its own workflow for
that (NextPodApp's `docs.yml`, hence the different file name here). To check
more files, list them:

```yaml
github_repos:
  NextRssApp:
    docs_check:
      asciidoc: [":(glob)*.adoc", "docs/*.adoc"]
```

`docs_check: false` removes the workflow. ansible-workstation uses it, for the
same reason as `prek: false`.

## OpenSpec skills

OpenSpec plans requirements but not architecture. Every repo gets two skills
in `.claude/skills/` that add it (standard `openspec_skills: true`):

propose → `openspec-plan-architecture` → apply →
`openspec-verify-architecture` → archive

The first records building blocks, interfaces and state machines in the
repo's architecture document before the implementation, the second checks the
code against it afterwards.

Change them in `roles/github_repo/files/skills/`, not in the repos: the next
run overwrites changes made there. Both skills come in one pull request, from
`ansible-github/openspec-skills`. To roll them out on their own:

```sh
ansible-playbook github.yml -e github_only_files=openspec-skills
```

`openspec_skills: false` removes them, `null` leaves them alone. OpenSpec's
own skills are not managed here.

## Lock-resource skill

Agents that run in parallel must not test on the same phone at once. Every
repo gets the skill `/lock-resource <resource name>` in
`.claude/skills/lock-resource/` (standard `lock_resource_skill: true`). The
agent that has a resource has its id in `/tmp/<resource name>-in-use`; the
others wait until the file changes. `lock_resource.py` does the locking and
needs only Python on Linux.

The resources are listed in
`roles/github_repo/files/skills/lock-resource/resources.txt`, so far
`android-pixel10a` and `android-pixel5`. Add new ones there, not in the repos:
the next run overwrites changes made there. All files come in one pull request,
from `ansible-github/lock-resource-skill`. To roll them out on their own:

```sh
ansible-playbook github.yml -e github_only_files=lock-resource-skill
```

`lock_resource_skill: false` removes the skill, `null` leaves it alone. The
lock only works between agents that share `/tmp`: one in a container with its
own `/tmp` does not see it.

## Code scanning and dependency review

Two checks GitHub offers for free on public repos (private ones would need
GitHub Advanced Security, so they are left out there):

- **CodeQL default setup** (`code_scanning_default_setup: true`): GitHub
  picks the languages (Kotlin, Python, JavaScript, the workflows
  themselves, ...) and scans every push and pull request; alerts are in the
  repo's Security tab. A repo with its own CodeQL workflow (dInfinityApp,
  NextAlarmApp, ShotgunApp, NextGalleryApp) sets `null`, because GitHub
  doesn't run both. `false` turns default setup off. The `codeql` profile
  goes further and makes a merge wait for the results.
- **Dependency review** (`dependency_review: {}`): every repo gets
  `.github/workflows/dependency-review.yml`, rendered from
  `roles/github_repo/templates/dependency-review.yml.j2`. A pull request that
  adds or updates a dependency with a known vulnerability of
  `fail_on_severity` (default `moderate`) or worse fails, and the check is
  required. It goes by GitHub's dependency graph: a Gradle build is only
  covered when the repo submits its dependencies
  (`gradle/actions/dependency-submission`, as NextGalleryApp and NextAlarmApp
  do). `null` leaves a repo with its own dependency review alone
  (NextGalleryApp); `false` removes the workflow.

## SonarQube Cloud

Every public repo is analysed on [SonarQube Cloud](https://sonarcloud.io)
from its CI, as the project `<owner>_<repo>`. Automatic analysis is off there,
because SonarQube Cloud rejects scans from CI while it is on, and it can't
read coverage. There are two ways to run the scan:

- **The `sonar` profile** (`sonar: {}`), for repos that measure no coverage:
  the playbook keeps `.github/workflows/sonar.yml`, rendered from
  `roles/github_repo/templates/sonar.yml.j2`, which scans pull requests and
  pushes to the default branch. Coverage is excluded, since all new code would
  count as uncovered.
- **The repo's own CI**, for repos whose build measures coverage (the Android
  apps) or that need more settings (AutomaticRecordDigitalizer). Their `sonar` stays `null`.

```yaml
github_repos:
  ansible-homeassistant:
    profiles: [claude-review, prek, ansible, sonar]
    sonar:
      exclusions: [vendor/**]   # left out of the analysis
      tests: [tests/**]         # analysed as test code
```

By hand, for a new repo: create the project, switch off its automatic
analysis and add the Actions secret `SONAR_TOKEN`. The playbook doesn't
manage the secret. The check is not required for a merge, so an outage of
SonarQube Cloud blocks nothing. `sonar: false` removes the workflow.

## Keeping the templates current

Renovate updates the action pins and the prek and betterleaks versions in
`roles/github_repo/templates/*.yml.j2`, like any workflow here, and the hook
versions in `lint/pre-commit-config.yaml.j2` (`renovate.json`). A version without an action pin carries a Jinja comment
on the line above, which does not reach the rendered file:

```yaml
{# renovate: datasource=github-releases depName=j178/prek #}
          prek-version: 0.6.0
```

The next playbook run takes a merged update to every repo. Renovate must not
update the generated files in the repos themselves, because the next run
would revert them.

The pins in `.github/workflows/shared-*.yml` need no playbook run: a merged
update applies everywhere at once (see
[The shared workflow](#the-shared-workflow)).

## Profile README

`roles/github_profile_readme` lists every public repo from `repos.yml` in the
README of the profile repo, sorted by name (case-insensitive, independent of the
order in `repos.yml`), with [shields.io](https://shields.io) badges for
the latest release, open issues, open pull requests by check status and the build status (check runs on the default
branch; `–` for repos without workflows). The badges update live; the playbook
only needs to run when repos are added, removed or renamed.

Three badges count the open pull requests that are `ready` to merge,
`in progress` or `failed`. Drafts are left out. `failed` includes merge
conflicts; `in progress` includes pull requests that wait for a review or have
no checks. Each badge links to all open pull requests without drafts.

The numbers come from `pr-status.json` on the branch `pr-status` of the profile
repo, which its own workflow `pr-status.yml` updates every 15 minutes. GitHub's
search (`status:failure`, `status:success`) is not used: its index can miss the
end of the last check and then keeps the pull request as `pending` until
something else changes on it.

Only the block between the `BEGIN repositories` / `END repositories` comments
is rewritten; the rest of the README is free text. Set `profile_readme: false`
on a repo to leave it out. Private repos are never listed. The profile repo's
`branch_protection` must stay disabled, because the table is committed directly
to `main`.

## Caveats

- **Removing a repo from the list does not archive or delete it**; it is just
  no longer managed. To archive it, set `archived: true` and run once.
- **Repos not in the list are never touched**, including the archived ones.
- **Private repos get no rulesets, secret scanning or auto-merge** — GitHub
  Free doesn't offer them on private repos. With GitHub Pro, set `rulesets_available: true`
  (in the standard or per repo).
- **Rulesets are matched by name** (`branch_protection.name`,
  `tag_protection.name`). Rulesets named `default-branch` or `Releases` are
  adopted and renamed (`github_ruleset_adopt_names`). Rulesets with other names
  are left alone. `enabled: false` deletes the managed ruleset.
- **"Auto-close issues with merged linked pull requests"** has no API (neither
  REST nor GraphQL). Set it by hand in each repo's settings.
- **Encrypt `vault.yml` and `vault_*.yml` before committing them.** The playbook
  refuses to run while one of them is unencrypted.
