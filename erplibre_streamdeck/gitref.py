# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The commit a clone's HEAD names, read from its files without git.

Standard library only: __main__ reads it before importing the deck, and
the Info page each time it polls. head_commit() follows HEAD to a loose
ref or a line of packed-refs, in the git directory and then in its
common directory, so a worktree reads as its clone does."""

import re
from pathlib import Path

# A full commit id, SHA-1 or SHA-256.
SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def first_line(path):
    """The first line of the text file `path`, stripped; None when it is
    missing, unreadable or empty."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            line = f.readline().strip()
    except OSError:
        return None
    return line or None


def git_dir(repo):
    """The git directory of the clone `repo`: its .git directory, or the
    one a .git file names (`gitdir: <path>`, relative to `repo`); None
    otherwise."""
    dot = Path(repo) / ".git"
    if dot.is_dir():
        return dot
    line = first_line(dot)
    if line and line.startswith("gitdir:"):
        target = Path(line[len("gitdir:"):].strip())
        target = target if target.is_absolute() else Path(repo) / target
        return target if target.is_dir() else None
    return None


def _packed_ref(path, ref):
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        if not line or line[0] in "#^":
            continue
        sha, _, name = line.partition(" ")
        if name.strip() == ref:
            return sha.strip()
    return None


def head_commit(repo):
    """The full commit id HEAD names in the clone `repo`: HEAD itself
    when detached, else the ref it points to, as a loose ref file or a
    line of packed-refs, looked up in the git directory and then in its
    common directory (a worktree's `commondir`). None when any of these
    is missing or not a commit id."""
    gd = git_dir(repo)
    if gd is None:
        return None
    head = first_line(gd / "HEAD")
    if head is None:
        return None
    sha = head
    if head.startswith("ref:"):
        ref = head[len("ref:"):].strip()
        bases = [gd]
        common = first_line(gd / "commondir")
        if common:
            path = Path(common)
            bases.append(path if path.is_absolute() else gd / path)
        sha = None
        for base in bases:
            sha = first_line(base / ref)
            if sha:
                break
        else:
            for base in bases:
                sha = _packed_ref(base / "packed-refs", ref)
                if sha:
                    break
    if not sha or not SHA.fullmatch(sha):
        return None
    return sha
