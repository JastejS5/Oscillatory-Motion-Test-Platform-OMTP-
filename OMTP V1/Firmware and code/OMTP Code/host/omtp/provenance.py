"""Software provenance for exported files (OMTP-TWIN-REQ TW-D3, TW-G6).

Host version, git commit and dirty-tree flag (cached; empty when git is not
available), and SHA-256 of files. Standard library only.
"""

from __future__ import annotations

import functools
import hashlib
import subprocess
from pathlib import Path

from . import __version__

REPO_DIR = Path(__file__).resolve().parents[1]


@functools.lru_cache(maxsize=1)
def git_info() -> dict[str, str]:
    """{'git_commit': <sha or ''>, 'git_dirty': '1'/'0'/''}."""
    def run(*args) -> str:
        return subprocess.run(["git", *args], cwd=REPO_DIR, capture_output=True, text=True, timeout=5).stdout.strip()

    try:
        commit = run("rev-parse", "HEAD")
        dirty = "1" if run("status", "--porcelain", "--untracked-files=no") else "0"
    except (OSError, subprocess.SubprocessError):
        return {"git_commit": "", "git_dirty": ""}
    return {"git_commit": commit, "git_dirty": dirty if commit else ""}


def host_items() -> dict[str, str]:
    """host.* metadata for run CSVs."""
    g = git_info()
    return {"version": __version__, "git_commit": g["git_commit"], "git_dirty": g["git_dirty"]}


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
