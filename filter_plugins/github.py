"""Filters that turn the repository settings into GitHub API requests and
compare them with what GitHub currently reports."""

import json
from copy import deepcopy

from ansible.errors import AnsibleFilterError

PAGES_DEFAULTS = {
    "build_type": "workflow",
    "source_branch": "main",
    "source_path": "/",
    "cname": None,
    "deploy_tags": None,  # tag patterns allowed to deploy; None = not managed
}
PAGES_ENVIRONMENT = "github-pages"
TEMPLATE_KEYS = {"owner", "repository", "include_all_branches"}
PULL_REQUEST_CREATION = ("all", "collaborators_only")
FORK_PR_APPROVAL = (
    "first_time_contributors_new_to_github",
    "first_time_contributors",
    "all_external_contributors",
)
CLAUDE_REVIEW_DEFAULTS = {
    "branches": None,  # PR target branches; None = the default branch
    # Model for the review itself. None = the action's default (Opus 5.5).
    "model": "opus",
    # Model forced on every subagent the review plugin starts. None = the
    # plugin's own choices (it asks for haiku, sonnet and opus ones), which
    # also gives the review a view from other models than the one that
    # wrote the code.
    "subagent_model": None,
    # Effort for the review and its subagents. None = the model's default
    # (medium for Opus 5.5).
    "effort": "high",
}
CLAUDE_EFFORTS = ("low", "medium", "high", "xhigh", "max")
PREK_DEFAULTS = {
    # Hooks CI leaves out, e.g. because another workflow already runs them.
    "skip": [],
}
BETTERLEAKS_DEFAULTS = {}  # no options yet: {} keeps the workflow as templated
DEPENDENCY_REVIEW_DEFAULTS = {
    # Lowest advisory severity that fails the pull request.
    "fail_on_severity": "moderate",
}
SEVERITIES = ("low", "moderate", "high", "critical")
DOCS_CHECK_DEFAULTS = {
    # git pathspecs of the AsciiDoc files to render on their own; the
    # default is the ones at the top level (README.adoc, ...). Not Antora
    # pages: they need the site's attributes and xrefs.
    "asciidoc": [":(glob)*.adoc"],
}
SONAR_DEFAULTS = {
    # Path patterns left out of the analysis, e.g. vendored code.
    "exclusions": [],
    # Path patterns of the tests, which SonarQube Cloud holds to other rules
    # than the code itself.
    "tests": [],
}

# Options of each file in the `lint` setting; null leaves the file alone.
LINT_DEFAULTS = {
    "editorconfig": {"extra": ""},
    "pre_commit": {
        "exclude": None,
        "hook_excludes": {},
        "check_only": False,
        "workflows": True,
        "extra_repos": [],
    },
    # Major version: 2 renamed some rules.
    "detekt": {"version": 1},
    # indent: spaces per level; null accepts any consistent indentation.
    "yamllint": {"line_length": 80, "indent": None, "ignore": []},
    "ansible_lint": {"offline": False, "exclude": []},
    "ruff": {
        "hook": False,
        "target_version": None,
        "src": [],
        "exclude": [],
        "extend_select": [],
        "ignore": [],
        "per_file_ignores": {},
    },
    "markdownlint": {"disable": [], "ignore": []},
}
# The hooks whose template has a place for an exclude.
LINT_HOOK_EXCLUDES = (
    "trailing-whitespace",
    "end-of-file-fixer",
    "check-shebang-scripts-are-executable",
)

# Settings sent with PATCH /repos/{owner}/{repo}; key names match the API.
REPO_FIELDS = [
    "description",
    "homepage",
    "visibility",
    "is_template",
    "default_branch",
    "has_issues",
    "has_wiki",
    "has_projects",
    "has_discussions",
    "allow_merge_commit",
    "allow_squash_merge",
    "allow_rebase_merge",
    "allow_auto_merge",
    "allow_update_branch",
    "delete_branch_on_merge",
    "merge_commit_title",
    "merge_commit_message",
    "squash_merge_commit_title",
    "squash_merge_commit_message",
    "pull_request_creation_policy",
]
# REPO_FIELDS where null means "not managed".
UNMANAGED_IF_NULL = {"pull_request_creation_policy"}
SECRET_SCANNING = ["secret_scanning", "secret_scanning_push_protection"]


# --- helpers ----------------------------------------------------------------


def _merge(base, override):
    if isinstance(base, dict) and isinstance(override, dict):
        out = deepcopy(base)
        for key, value in override.items():
            out[key] = _merge(base.get(key), value)
        return out
    return deepcopy(override)


def _check_keys(path, value, allowed):
    unknown = set(value) - set(allowed)
    if unknown:
        raise AnsibleFilterError(
            "%s: unknown setting(s) %s; allowed: %s"
            % (path, ", ".join(sorted(unknown)), ", ".join(sorted(allowed)))
        )


def _norm(value):
    """Normalise for comparison: sort lists so order doesn't matter."""
    if isinstance(value, dict):
        return {k: _norm(v) for k, v in value.items()}
    if isinstance(value, list):
        return sorted((_norm(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
    return value


def _covers(current, desired):
    """True if every key in `desired` has the same value in `current`.
    Extra keys GitHub adds to its responses are ignored."""
    if isinstance(desired, dict):
        return isinstance(current, dict) and all(
            _covers(current.get(k), v) for k, v in desired.items()
        )
    return _norm(current) == _norm(desired)


def _show(value):
    return json.dumps(value, sort_keys=True)


# --- settings ---------------------------------------------------------------


def _lint_settings(path, lint):
    """Validate the `lint` setting and fill in the options left out."""
    _check_keys(path, lint, set(LINT_DEFAULTS) | {"obsolete"})
    out = {"obsolete": lint["obsolete"]}
    for key, defaults in LINT_DEFAULTS.items():
        value = lint[key]
        if value is None:
            out[key] = None
            continue
        where = "%s.%s" % (path, key)
        if not isinstance(value, dict):
            raise AnsibleFilterError(where + ": must be null or a dict")
        _check_keys(where, value, defaults)
        out[key] = _merge(defaults, value)
        for option, default in defaults.items():
            if default is not None and not isinstance(out[key][option], type(default)):
                raise AnsibleFilterError(
                    "%s.%s: must be a %s" % (where, option, type(default).__name__)
                )
    if out["pre_commit"]:
        _check_keys(
            path + ".pre_commit.hook_excludes",
            out["pre_commit"]["hook_excludes"],
            LINT_HOOK_EXCLUDES,
        )
    return out


def github_settings(repo, name, standard, profiles):
    """Merge standard -> profiles -> repo entry and validate the result."""
    repo = dict(repo or {})
    merged = deepcopy(standard)
    for profile in repo.pop("profiles", []) or []:
        if profile not in profiles:
            raise AnsibleFilterError(
                "%s: unknown profile '%s'; defined: %s"
                % (name, profile, ", ".join(sorted(profiles)))
            )
        _check_keys("profile %s" % profile, profiles[profile] or {}, standard)
        merged = _merge(merged, profiles[profile] or {})
    _check_keys(name, repo, standard)
    merged = _merge(merged, repo)

    merged["lint"] = _lint_settings(name + ".lint", merged["lint"])
    for section in ("branch_protection", "tag_protection"):
        _check_keys("%s.%s" % (name, section), merged[section], standard[section])
    if merged["template"] is not None:
        _check_keys(name + ".template", merged["template"], TEMPLATE_KEYS)
    if isinstance(merged["pages"], dict):
        _check_keys(name + ".pages", merged["pages"], PAGES_DEFAULTS)
        merged["pages"] = _merge(PAGES_DEFAULTS, merged["pages"])
        if merged["pages"]["build_type"] not in ("workflow", "legacy"):
            raise AnsibleFilterError(name + ': pages.build_type must be "workflow" or "legacy"')
        tags = merged["pages"]["deploy_tags"]
        if tags is not None and not (
            isinstance(tags, list) and all(isinstance(t, str) and t for t in tags)
        ):
            raise AnsibleFilterError(
                name + ": pages.deploy_tags must be null or a list of tag patterns"
            )
    elif merged["pages"] not in (None, False):
        raise AnsibleFilterError(name + ": pages must be null, false or a dict")
    if isinstance(merged["claude_review"], dict):
        _check_keys(name + ".claude_review", merged["claude_review"], CLAUDE_REVIEW_DEFAULTS)
        merged["claude_review"] = _merge(CLAUDE_REVIEW_DEFAULTS, merged["claude_review"])
        if merged["claude_review"]["branches"] is None:
            merged["claude_review"]["branches"] = [merged["default_branch"]]
        if not merged["claude_review"]["branches"]:
            raise AnsibleFilterError(name + ": claude_review.branches must not be empty")
        if merged["claude_review"]["effort"] not in (None,) + CLAUDE_EFFORTS:
            raise AnsibleFilterError(
                "%s: claude_review.effort must be null or one of %s"
                % (name, ", ".join(CLAUDE_EFFORTS))
            )
    elif merged["claude_review"] not in (None, False):
        raise AnsibleFilterError(name + ": claude_review must be null, false or a dict")
    if isinstance(merged["prek"], dict):
        _check_keys(name + ".prek", merged["prek"], PREK_DEFAULTS)
        merged["prek"] = _merge(PREK_DEFAULTS, merged["prek"])
    elif merged["prek"] not in (None, False):
        raise AnsibleFilterError(name + ": prek must be null, false or a dict")
    if isinstance(merged["betterleaks"], dict):
        _check_keys(name + ".betterleaks", merged["betterleaks"], BETTERLEAKS_DEFAULTS)
    elif merged["betterleaks"] not in (None, False):
        raise AnsibleFilterError(name + ": betterleaks must be null, false or a dict")
    if isinstance(merged["docs_check"], dict):
        _check_keys(name + ".docs_check", merged["docs_check"], DOCS_CHECK_DEFAULTS)
        merged["docs_check"] = _merge(DOCS_CHECK_DEFAULTS, merged["docs_check"])
        paths = merged["docs_check"]["asciidoc"]
        # Not empty: `git ls-files --` with no pathspec lists every file.
        if not (
            isinstance(paths, list)
            and paths
            and all(isinstance(p, str) and p and " " not in p for p in paths)
        ):
            raise AnsibleFilterError(
                name
                + ": docs_check.asciidoc must be a non-empty list of git pathspecs without spaces"
            )
    elif merged["docs_check"] not in (None, False):
        raise AnsibleFilterError(name + ": docs_check must be null, false or a dict")
    if isinstance(merged["sonar"], dict):
        _check_keys(name + ".sonar", merged["sonar"], SONAR_DEFAULTS)
        merged["sonar"] = _merge(SONAR_DEFAULTS, merged["sonar"])
        for key, paths in merged["sonar"].items():
            # They end up in one scanner argument, separated by commas.
            if not (
                isinstance(paths, list)
                and all(isinstance(p, str) and p and not set(p) & set(" ,") for p in paths)
            ):
                raise AnsibleFilterError(
                    "%s: sonar.%s must be a list of path patterns without spaces or commas"
                    % (name, key)
                )
    elif merged["sonar"] not in (None, False):
        raise AnsibleFilterError(name + ": sonar must be null, false or a dict")
    if merged["android_signing"] not in (True, False):
        raise AnsibleFilterError(name + ": android_signing must be true or false")
    if merged["openspec_skills"] not in (None, True, False):
        raise AnsibleFilterError(name + ": openspec_skills must be null, true or false")
    if merged["lock_resource_skill"] not in (None, True, False):
        raise AnsibleFilterError(name + ": lock_resource_skill must be null, true or false")
    if isinstance(merged["dependency_review"], dict):
        _check_keys(
            name + ".dependency_review", merged["dependency_review"], DEPENDENCY_REVIEW_DEFAULTS
        )
        merged["dependency_review"] = _merge(
            DEPENDENCY_REVIEW_DEFAULTS, merged["dependency_review"]
        )
        if merged["dependency_review"]["fail_on_severity"] not in SEVERITIES:
            raise AnsibleFilterError(
                "%s: dependency_review.fail_on_severity must be one of %s"
                % (name, ", ".join(SEVERITIES))
            )
    elif merged["dependency_review"] not in (None, False):
        raise AnsibleFilterError(name + ": dependency_review must be null, false or a dict")
    if merged["devcontainer"] not in (True, False):
        raise AnsibleFilterError(name + ": devcontainer must be true or false")
    if merged["code_scanning_default_setup"] not in (None, True, False):
        raise AnsibleFilterError(name + ": code_scanning_default_setup must be null, true or false")
    if merged["pull_request_creation_policy"] not in (None,) + PULL_REQUEST_CREATION:
        raise AnsibleFilterError(
            "%s: pull_request_creation_policy must be null or one of %s"
            % (name, ", ".join(PULL_REQUEST_CREATION))
        )
    if merged["fork_pr_approval"] not in (None,) + FORK_PR_APPROVAL:
        raise AnsibleFilterError(
            "%s: fork_pr_approval must be null or one of %s" % (name, ", ".join(FORK_PR_APPROVAL))
        )
    if merged["visibility"] not in ("public", "private"):
        raise AnsibleFilterError(name + ': visibility must be "public" or "private"')
    if not (
        merged["allow_merge_commit"] or merged["allow_squash_merge"] or merged["allow_rebase_merge"]
    ):
        raise AnsibleFilterError(name + ": at least one merge method must be allowed")

    if merged["rulesets_available"] is None:
        merged["rulesets_available"] = merged["visibility"] == "public"
    # Pages, fork approval, CodeQL and dependency review are only managed on
    # public repositories (the last two need GitHub Advanced Security on
    # private ones).
    if merged["visibility"] == "private":
        merged["pages"] = None
        merged["fork_pr_approval"] = None
        merged["code_scanning_default_setup"] = None
        merged["dependency_review"] = None
    merged["tag_protection"]["patterns"] = [
        p if p.startswith(("refs/", "~")) else "refs/tags/" + p
        for p in merged["tag_protection"]["patterns"]
    ]
    return merged


def github_obsolete_files(paths):
    """Entries like github_lint_files for files to remove: no key."""
    return [{"key": "", "path": path} for path in paths]


def github_create_request(s, name, owner, is_org, api):
    """URL and body to create a repository (optionally from a template)."""
    private = s["visibility"] == "private"
    if s["template"]:
        t = s["template"]
        body = {
            "owner": owner,
            "name": name,
            "description": s["description"],
            "private": private,
            "include_all_branches": t.get("include_all_branches", False),
        }
        return {"url": "%s/repos/%s/%s/generate" % (api, t["owner"], t["repository"]), "body": body}
    body = {
        "name": name,
        "description": s["description"],
        "homepage": s["homepage"],
        "private": private,
        "auto_init": s["auto_init"],
    }
    for key in ("gitignore_template", "license_template"):
        if s[key]:
            body[key] = s[key]
    url = "%s/orgs/%s/repos" % (api, owner) if is_org else "%s/user/repos" % api
    return {"url": url, "body": body}


def github_repo_diff(s, current):
    """PATCH body for /repos/{owner}/{repo} with only the differing settings."""
    patch, changes = {}, []
    # GitHub rejects commit message settings for a disallowed merge method.
    skip = set()
    if not s["allow_merge_commit"]:
        skip |= {"merge_commit_title", "merge_commit_message"}
    if not s["allow_squash_merge"]:
        skip |= {"squash_merge_commit_title", "squash_merge_commit_message"}
    # Like rulesets, auto-merge on private repos needs a paid plan; GitHub
    # Free silently ignores it.
    if not s["rulesets_available"]:
        skip.add("allow_auto_merge")
    for key in REPO_FIELDS:
        if key in skip or (key in UNMANAGED_IF_NULL and s[key] is None):
            continue
        want, have = s[key], current.get(key)
        if isinstance(want, str) and have is None:
            have = ""
        if want != have:
            patch[key] = want
            changes.append("%s: %s -> %s" % (key, _show(have), _show(want)))

    if s["visibility"] == "public":
        status = "enabled" if s["secret_scanning"] else "disabled"
        sa = current.get("security_and_analysis") or {}
        for key in SECRET_SCANNING:
            have = (sa.get(key) or {}).get("status")
            if have != status:
                patch.setdefault("security_and_analysis", {})[key] = {"status": status}
                changes.append("%s: %s -> %s" % (key, have, status))

    want, have = sorted(s["topics"]), sorted(current.get("topics") or [])
    topics = None
    if want != have:
        topics = {"body": {"names": want}, "change": "%s -> %s" % (_show(have), _show(want))}

    return {"patch": patch, "topics": topics, "changes": changes}


def github_pages_diff(s, current):
    """Pages request: {method, body, changes} or None. `current` is the
    GET /pages response (None if there is no site)."""
    p = s["pages"]
    if p is None:
        return None
    if p is False:
        return {"method": "DELETE", "body": None, "changes": ["remove site"]} if current else None

    body = {"build_type": p["build_type"]}
    if p["build_type"] == "legacy":
        body["source"] = {"branch": p["source_branch"], "path": p["source_path"]}
    if not current:
        return {"method": "POST", "body": body, "changes": ["create %s site" % p["build_type"]]}

    changes = []
    if current.get("build_type") != p["build_type"]:
        changes.append("build_type: %s -> %s" % (current.get("build_type"), p["build_type"]))
    if p["build_type"] == "legacy" and not _covers(current.get("source"), body["source"]):
        changes.append("source: %s -> %s" % (_show(current.get("source")), _show(body["source"])))
    if current.get("cname") != p["cname"]:
        changes.append("cname: %s -> %s" % (current.get("cname"), p["cname"]))
        body["cname"] = p["cname"]
    return {"method": "PUT", "body": body, "changes": changes} if changes else None


def github_pages_tag_policies(s, env, policies, name):
    """Tag deployment policies of the github-pages environment, so that a
    workflow run for a tag (e.g. a release) may deploy the site. Branch
    policies are left alone.

    `env` is the GET /environments/github-pages response (None if the
    environment doesn't exist yet), `policies` its deployment branch
    policies. Returns None if nothing is to be done, else
    {create_env, add: [pattern], remove: [{id, name}], changes}."""
    p = s["pages"]
    if not isinstance(p, dict) or p["build_type"] != "workflow" or p["deploy_tags"] is None:
        return None
    if env is not None:
        dbp = env.get("deployment_branch_policy")
        if dbp is None:
            return None  # any branch or tag may deploy
        if not dbp.get("custom_branch_policies"):
            raise AnsibleFilterError(
                "%s: the %s environment only allows protected branches, so tags can't be "
                'added. Switch it to "Selected branches and tags" in the repository settings.'
                % (name, PAGES_ENVIRONMENT)
            )

    want = list(dict.fromkeys(p["deploy_tags"]))
    have = {x["name"]: x["id"] for x in policies or [] if x.get("type") == "tag"}
    add = [t for t in want if t not in have]
    remove = [{"id": i, "name": n} for n, i in have.items() if n not in want]
    changes = (
        (
            ["create environment with deployments from %s" % s["default_branch"]]
            if env is None
            else []
        )
        + ["allow tag %s" % t for t in add]
        + ["disallow tag %s" % r["name"] for r in remove]
    )
    if not changes:
        return None
    return {"create_env": env is None, "add": add, "remove": remove, "changes": changes}


# --- rulesets ---------------------------------------------------------------


def _merge_methods(s):
    return [
        m
        for m, on in (
            ("merge", s["allow_merge_commit"]),
            ("squash", s["allow_squash_merge"]),
            ("rebase", s["allow_rebase_merge"]),
        )
        if on
    ]


# The checks of the workflows this playbook manages: the setting that turns
# the workflow on, and the job name GitHub reports as the check. Required on
# the default branch while the workflow is managed. Only GitHub Actions may
# report them (its app id), so a status posted by anything else, a token in a
# script for instance, doesn't count.
MANAGED_CHECKS = (
    ("prek", "prek"),
    ("betterleaks", "betterleaks"),
    ("docs_check", "docs-check"),
    ("dependency_review", "dependency-review"),
)
GITHUB_ACTIONS_APP_ID = 15368


def _required_checks(s, workflows_on_default):
    """A managed check is required only once its workflow file
    (.github/workflows/<job>.yml) is on the default branch. Otherwise nothing
    reports it on a pull request that doesn't add that file, and the
    playbook's own pull requests, one per workflow file, would each wait for
    a check only the other one brings: none of them could be merged."""
    bp = s["branch_protection"]
    checks = [{"context": c} for c in bp["required_status_checks"]]
    if bp["require_managed_checks"]:
        checks += [
            {"context": job, "integration_id": GITHUB_ACTIONS_APP_ID}
            for key, job in MANAGED_CHECKS
            if isinstance(s[key], dict)
            and job not in bp["required_status_checks"]
            and job + ".yml" in workflows_on_default
        ]
    return checks


RULESET_SECTIONS = {"branch": "branch_protection", "tag": "tag_protection"}


def github_ruleset(s, kind, workflows_on_default=()):
    """Desired ruleset body for kind 'branch' (default branch) or 'tag'
    (releases), or None if it must not exist. workflows_on_default: the file
    names in .github/workflows/ on the default branch."""
    if kind == "branch":
        bp = s["branch_protection"]
        if not bp["enabled"]:
            return None
        rules = [{"type": "non_fast_forward"}]
        if bp["restrict_deletions"]:
            rules.append({"type": "deletion"})
        if bp["required_linear_history"]:
            rules.append({"type": "required_linear_history"})
        if bp["require_pull_request"]:
            rules.append(
                {
                    "type": "pull_request",
                    "parameters": {
                        "allowed_merge_methods": _merge_methods(s),
                        "required_approving_review_count": bp["required_approving_review_count"],
                        "dismiss_stale_reviews_on_push": bp["dismiss_stale_reviews_on_push"],
                        "required_review_thread_resolution": bp[
                            "required_review_thread_resolution"
                        ],
                        "require_extra_approval_for_unattributed_changes": bp[
                            "require_extra_approval_for_unattributed_changes"
                        ],
                        "require_code_owner_review": False,
                        "require_last_push_approval": False,
                        "required_reviewers": [],
                    },
                }
            )
        checks = _required_checks(s, workflows_on_default)
        if checks:
            rules.append(
                {
                    "type": "required_status_checks",
                    "parameters": {
                        "required_status_checks": checks,
                        "strict_required_status_checks_policy": False,
                        "do_not_enforce_on_create": False,
                    },
                }
            )
        rules.extend(deepcopy(bp["extra_rules"]))
        return {
            "name": bp["name"],
            "target": "branch",
            "enforcement": "active",
            "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
            "bypass_actors": [],
            "rules": rules,
        }
    if kind == "tag":
        tp = s["tag_protection"]
        if not tp["enabled"]:
            return None
        return {
            "name": tp["name"],
            "target": "tag",
            "enforcement": "active",
            "conditions": {"ref_name": {"include": list(tp["patterns"]), "exclude": []}},
            "bypass_actors": [],
            "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}],
        }
    raise AnsibleFilterError("unknown ruleset kind " + kind)


def github_ruleset_find(rulesets, s, kind, adopt_names):
    """Id of the existing ruleset for `kind` (0 if none): matched by its
    configured name, else by one of the adoptable names (same target)."""
    name = s[RULESET_SECTIONS[kind]]["name"]
    candidates = [r for r in rulesets or [] if r.get("target") == kind]
    for names in ([name], adopt_names.get(kind, [])):
        for r in candidates:
            if r.get("name") in names:
                return r["id"]
    return 0


def github_ruleset_diff(desired, current):
    """List of differences between the desired body and GET /rulesets/{id}."""
    changes = []
    for key in ("name", "target", "enforcement"):
        if current.get(key) != desired[key]:
            changes.append("%s: %s -> %s" % (key, current.get(key), desired[key]))
    if not _covers(current.get("conditions"), desired["conditions"]):
        changes.append(
            "conditions: %s -> %s"
            % (_show(current.get("conditions")), _show(desired["conditions"]))
        )
    if _norm(current.get("bypass_actors") or []) != _norm(desired["bypass_actors"]):
        changes.append("bypass_actors: %s -> []" % _show(current.get("bypass_actors")))

    have = {r["type"]: r.get("parameters") for r in current.get("rules") or []}
    want = {r["type"]: r.get("parameters") for r in desired["rules"]}
    for rule in sorted(set(have) - set(want)):
        changes.append("rule %s: remove" % rule)
    for rule in sorted(set(want) - set(have)):
        changes.append("rule %s: add" % rule)
    for rule in sorted(set(want) & set(have)):
        if want[rule] and not _covers(have[rule], want[rule]):
            for key, value in want[rule].items():
                current_value = (have[rule] or {}).get(key)
                if not _covers(current_value, value):
                    changes.append(
                        "rule %s.%s: %s -> %s" % (rule, key, _show(current_value), _show(value))
                    )
    return changes


# --- profile README ---------------------------------------------------------

README_BEGIN = "<!-- BEGIN repositories: generated by ansible-github, do not edit by hand -->"
README_END = "<!-- END repositories -->"


def github_readme_update(text, section, heading=""):
    """Replace the generated block in `text`, or append it (with `heading`)."""
    block = "%s\n%s\n%s" % (README_BEGIN, section.strip(), README_END)
    start, end = text.find(README_BEGIN), text.find(README_END)
    if start != -1 and end > start:
        return text[:start] + block + text[end + len(README_END) :]
    return text.rstrip() + "\n\n" + (heading.strip() + "\n\n" if heading else "") + block + "\n"


class FilterModule:
    def filters(self):
        return {
            "github_settings": github_settings,
            "github_obsolete_files": github_obsolete_files,
            "github_create_request": github_create_request,
            "github_repo_diff": github_repo_diff,
            "github_pages_diff": github_pages_diff,
            "github_pages_tag_policies": github_pages_tag_policies,
            "github_ruleset": github_ruleset,
            "github_ruleset_find": github_ruleset_find,
            "github_ruleset_diff": github_ruleset_diff,
            "github_readme_update": github_readme_update,
        }
