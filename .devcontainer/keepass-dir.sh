#!/usr/bin/env bash
# Prepares the host folder that devcontainer.json mounts:
# ~/.keepass-ansible-github, the same path on every machine, so the repository
# names no machine-specific one. Runs on the host as the
# initializeCommand, before the container starts.
#
# - KEEPASS_GITHUB_DIR set to a folder: ~/.keepass-ansible-github becomes a
#   link to it (Docker follows the link when it binds the folder).
# - KEEPASS_GITHUB_DIR unset: a link made earlier is kept, so setting
#   it once is enough, also for an editor started without it in its
#   environment. Without one, ~/.keepass-ansible-github is an empty folder: the
#   container starts, there is just no database for keepassxc-cli.
#
# A non-empty folder at ~/.keepass-ansible-github is never replaced.
set -euo pipefail

link="${HOME}/.keepass-ansible-github"
target="${KEEPASS_GITHUB_DIR:-}"

if [[ -n "${target}" && ! -d "${target}" ]]; then
  echo "keepass-dir: KEEPASS_GITHUB_DIR=${target} is not a folder; ignored" >&2
  target=""
fi

if [[ -n "${target}" ]]; then
  if [[ -d "${link}" && ! -L "${link}" ]]; then
    # An empty folder from an earlier start without KEEPASS_GITHUB_DIR.
    rmdir "${link}" 2>/dev/null || {
      echo "keepass-dir: ${link} is a folder with files in it; not replaced by a link to ${target}" >&2
      exit 0
    }
  fi
  ln -sfn "${target}" "${link}"
  exit 0
fi

# A link whose folder is gone (an unmounted drive) would stop the
# container from starting.
if [[ -L "${link}" && ! -e "${link}" ]]; then
  echo "keepass-dir: ${link} points to $(readlink "${link}"), which does not exist; replaced by an empty folder" >&2
  rm "${link}"
fi
mkdir -p "${link}"
