# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The running deck program's version, in a file the extension reads.

A running process keeps the code it loaded at its start, while the
clone on disk may have moved since: the extension's Versions submenu
compares the two. record() writes, once the deck lock is taken and
the program's code imports,
$XDG_STATE_HOME/erplibre-home/deck_running.json (running_file()):

    {"format": 1, "contract": "<X.Y>", "commit": "<sha>" | null,
     "pid": <integer>, "started_at": <epoch seconds>}

`contract` is CONTRACT_VERSION as this process imported it, `commit` the
full commit id the clone's HEAD named at that moment (gitref, no git
process), null when it cannot be read. A hot reload execs the program
again under the same PID, so its new start writes the file again with
the new code's version. The file is replaced atomically (jsonfile).
forget() removes it at a stop, only while it still names this process;
a process killed without a stop leaves it behind, and a reader trusts
it only while `pid` runs a program whose command line names
erplibre_streamdeck.

Standard library only, like gitref and jsonfile."""

import json
import os
import time

from erplibre_streamdeck import CONTRACT_VERSION, gitref, jsonfile, paths

FILE_NAME = "deck_running.json"
FORMAT = 1


def running_file():
    """$XDG_STATE_HOME/erplibre-home/deck_running.json, read at call
    time (paths.state_dir())."""
    return paths.state_dir() / FILE_NAME


def describe(pid=None, now=None, deck_dir=None):
    """The dict record() writes, for the process `pid` (None: this one)
    started at `now` (None: time.time()), its commit read in the clone
    `deck_dir` (None: paths.DECK_DIR)."""
    return {
        "format": FORMAT,
        "contract": CONTRACT_VERSION,
        "commit": gitref.head_commit(
            paths.DECK_DIR if deck_dir is None else deck_dir
        ),
        "pid": os.getpid() if pid is None else pid,
        "started_at": time.time() if now is None else now,
    }


def record(path=None, **kwargs):
    """Write describe(**kwargs) to `path` (None: running_file()),
    atomically. Raises OSError when it cannot be written."""
    jsonfile.write_atomic(
        running_file() if path is None else path, describe(**kwargs)
    )


def forget(path=None, pid=None):
    """Remove `path` (None: running_file()) when it names the process
    `pid` (None: this one); leave any other file, or none, as it is.
    True when it was removed."""
    path = running_file() if path is None else path
    pid = os.getpid() if pid is None else pid
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict) or data.get("pid") != pid:
        return False
    try:
        os.unlink(path)
    except OSError:
        return False
    return True
