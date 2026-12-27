"""Check, and on request fix, that KeePass holds every vault secret.

Every vault-encrypted file below group_vars/ and the vault password are
also kept in a KeePass database outside the repository,
ansible-github.kdbx, laid out after the repository's paths like the ones
of ansible-drehtuer:

  vault-encrypted file -> entry <name> in group <directory>, with the
                          decrypted content as attachment <name>
  the vault password   -> entry ansible-vault in group encryption

The default is a dry run: it lists what would be added or updated and the
entries only KeePass has, writes nothing, and fails if something differs.
--apply writes, --create makes the database first. Nothing is ever deleted
from KeePass, and no secret is printed, only entry paths.

It goes through keepassxc-cli (the devcontainer has it): KeePass 2 on
Windows refused databases that pykeepass had saved. Close KeePass on every
device before --apply, so none of them overwrites the change with its own
copy.

  python scripts/keepass_sync.py [--apply | --create] [--dir DIR]
"""

import argparse
import getpass
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ansible.parsing.vault import VaultLib, VaultSecret

ROOT = Path(__file__).resolve().parents[1]
VAULT_FILE = ROOT / "vault/secret"
VAULT_ENTRY = "encryption/ansible-vault"
DATABASE = "ansible-github.kdbx"
FOLDER = Path.home() / ".keepass-ansible-github"


class KeePassError(Exception):
    """keepassxc-cli failed."""


def read_vault():
    """Return the entry paths, and {entry path: content}.

    Apart, so that what is printed, the paths, never comes from where the
    secrets are kept.
    """
    if not VAULT_FILE.is_file():
        raise SystemExit(f"{VAULT_FILE} not found")
    password = VAULT_FILE.read_bytes().strip()
    vault = VaultLib([("default", VaultSecret(password))])
    names = [VAULT_ENTRY]
    values = {VAULT_ENTRY: password}
    for path in sorted((ROOT / "group_vars").rglob("*")):
        if path.is_file() and (content := path.read_bytes()).startswith(b"$ANSIBLE_VAULT"):
            name = path.relative_to(ROOT).as_posix()
            names.append(name)
            values[name] = vault.decrypt(content)
    return names, values


class KeePass:
    """The database, driven through keepassxc-cli."""

    def __init__(self, path, master):
        self.path = str(path)
        self.master = master

    def run(self, command, *args, stdin=None):
        """Run one command on the database and return its output."""
        # The master password comes first, then any password the command asks
        # for. On stdin, because arguments show up in the process list.
        lines = [self.master] if stdin is None else [self.master, stdin]
        proc = subprocess.run(
            ["keepassxc-cli", command, *args],
            input="".join(f"{line}\n" for line in lines).encode(),
            capture_output=True,
        )
        if proc.returncode != 0:
            error = proc.stderr.decode(errors="replace").strip()
            raise KeePassError(f"keepassxc-cli {command} failed: {error}")
        return proc.stdout

    def create(self):
        # Asks for the new password twice.
        self.run("db-create", "-q", "-p", self.path, stdin=self.master)

    def listing(self):
        """Return the paths of all groups and of all entries."""
        lines = self.run("ls", "-R", "-f", self.path).decode().splitlines()
        # An empty group is listed as `<group>/[empty]`.
        lines = [line for line in lines if not line.endswith("[empty]")]
        groups = {line.rstrip("/") for line in lines if line.endswith("/")}
        entries = {line for line in lines if not line.endswith("/")}
        return groups, entries

    def read(self, entry):
        """Return what an existing entry holds, None if it has no attachment."""
        if entry == VAULT_ENTRY:
            out = self.run("show", "-s", "-a", "password", self.path, entry)
            return out.removesuffix(b"\n")
        try:
            return self.run(
                "attachment-export", "--stdout", self.path, entry, entry.rsplit("/", 1)[1]
            )
        except KeePassError:
            return None

    def add_group(self, group, groups):
        """Create a group and its parents where they are missing."""
        parts = group.split("/")
        for end in range(1, len(parts) + 1):
            prefix = "/".join(parts[:end])
            if prefix not in groups:
                self.run("mkdir", "-q", self.path, prefix)
                groups.add(prefix)

    def store(self, entry, exists, data):
        """Add or update an entry."""
        if entry == VAULT_ENTRY:
            command = "edit" if exists else "add"
            self.run(command, "-q", "-p", self.path, entry, stdin=data.decode())
            return
        if not exists:
            self.run("add", "-q", self.path, entry)
        # The plaintext only touches memory-backed /dev/shm, readable by this
        # user alone, for as long as keepassxc-cli takes to read it.
        with tempfile.NamedTemporaryFile(dir="/dev/shm") as tmp:
            tmp.write(data)
            tmp.flush()
            self.run(
                "attachment-import", "-q", "-f", self.path, entry, entry.rsplit("/", 1)[1], tmp.name
            )


def sync(kp, names, values, apply):
    """Report, and with apply write, what differs. Return the count."""
    groups, entries = kp.listing()
    changes = 0
    for name in names:
        exists = name in entries
        if exists and kp.read(name) == values[name]:
            continue
        changes += 1
        print(f"  {'update' if exists else 'add'}: {name}")
        if apply:
            kp.add_group(name.rsplit("/", 1)[0], groups)
            kp.store(name, exists, values[name])

    for entry in sorted(entries.difference(names)):
        if not entry.startswith("Recycle Bin/"):
            print(f"  only in KeePass, left alone: {entry}")
    if changes:
        print(f"  {changes} change(s) {'written' if apply else 'not written, see --apply'}")
    else:
        print("  up to date")
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true", help="write the changes")
    parser.add_argument("--create", action="store_true", help="create the database, then --apply")
    parser.add_argument(
        "--dir",
        type=Path,
        default=FOLDER,
        help="folder with the database (default: ~/.keepass-ansible-github)",
    )
    args = parser.parse_args()
    if not shutil.which("keepassxc-cli"):
        raise SystemExit("keepassxc-cli not found: run this in the devcontainer")
    path = args.dir / DATABASE
    if args.create and path.exists():
        raise SystemExit(f"{path} exists already, use --apply")
    if args.create and not args.dir.is_dir():
        raise SystemExit(f"{args.dir} is not a folder")
    if not args.create and not path.is_file():
        raise SystemExit(f"{path} not found: see README.md, 'KeePass', or use --create")

    names, values = read_vault()
    print(f"{path}: {len(names)} secret(s) in the repository")
    master = getpass.getpass(f"Master password for {DATABASE}: ")
    kp = KeePass(path, master)
    if args.create:
        if not master or getpass.getpass("Repeat it: ") != master:
            raise SystemExit("The passwords are empty or differ, nothing created")
        kp.create()
    apply = args.apply or args.create
    changes = sync(kp, names, values, apply)
    return 1 if changes and not apply else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeePassError as error:
        sys.exit(str(error))
