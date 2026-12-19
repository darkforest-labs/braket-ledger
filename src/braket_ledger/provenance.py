"""
Which code and which package versions a submission came from.

A record written without these can never get them back: by the time a
result looks odd, the script has been edited and the SDK upgraded. Nothing
here identifies you or your machine: no user name, host name, path or
remote URL is read.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from collections.abc import Iterable
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

# Recorded when installed. Pass your own list to `provenance` to add to it.
PACKAGES = (
    "braket-ledger",
    "amazon-braket-sdk",
    "amazon-braket-schemas",
    "amazon-braket-default-simulator",
    "amazon-braket-pennylane-plugin",
    "bloqade",
    "bloqade-analog",
    "boto3",
    "numpy",
    "pennylane",
    "pytket-braket",
    "qbraid",
    "qiskit",
    "qiskit-braket-provider",
)


def provenance(
    repo: Path | str | None = None, packages: Iterable[str] = PACKAGES
) -> dict[str, Any]:
    """The Python version, installed package versions, and the git commit of `repo`.

    `repo` is any directory inside the repository; the default is the
    current directory. `git` holds `commit` and `dirty`, which is true when
    a tracked file has uncommitted changes. New untracked files, such as
    results, do not count.

    Never raises: outside a repository, or without git, the reason is
    recorded under `git_error` and the versions are still returned.
    """
    out: dict[str, Any] = {"python": sys.version.split()[0], "packages": {}}
    for name in packages:
        try:
            out["packages"][name] = version(name)
        except PackageNotFoundError:
            pass
    try:
        where = str(Path(repo) if repo is not None else Path.cwd())
        out["git"] = {"commit": _git(where, "rev-parse", "HEAD")}
        changed = _git(where, "status", "--porcelain", "--untracked-files=no")
        out["git"]["dirty"] = bool(changed)
    except subprocess.CalledProcessError as e:
        out["git_error"] = (e.stderr or "").strip().splitlines()[0] if e.stderr else repr(e)
    except Exception as e:  # noqa: BLE001 - recorded, never raised
        out["git_error"] = repr(e)
    return out


def _git(where: str, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", where, *args], capture_output=True, text=True, timeout=10, check=True
    )
    return done.stdout.strip()


def content_hash(content: str | bytes) -> str:
    """`sha256:` and the hex digest of `content`; text is hashed as UTF-8.

    Enough to tell later whether two tasks ran the same program, or whether
    a program rebuilt from the code matches the one that was sent.
    """
    data = content.encode("utf-8") if isinstance(content, str) else content
    return "sha256:" + hashlib.sha256(data).hexdigest()
