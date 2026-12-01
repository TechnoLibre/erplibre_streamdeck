# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""ERPLibre's doctor, script/todo/erplibre_home_doctor.py, as the deck
runs it: with the checkout's .venv.erplibre interpreter, from the
checkout's root.

read_report() runs `--json` and returns the catalogue, every problem
checked and normalised (ids and groups of the alert book's pattern,
severity "broken" or "degraded", probe_ok True, False or None, repairs
with an id and a kind). repair_command() runs `--repair-command` and
returns the exact command of a terminal repair, which the doctor
refuses for any other kind. The terminal of a repair runs
`--run-repair <id>`, which shows that command and asks before running
it: a sudo password is typed there, never through the deck.

Every function here runs a process and waits for it: call them away
from the kernel lock (a job, a thread of the plugin). None raises."""

import json
import os
import shutil
import subprocess
from pathlib import Path

from erplibre_streamdeck import alerts

FORMAT = 1
DOCTOR_REL = ("script", "todo", "erplibre_home_doctor.py")
PYTHON_REL = (".venv.erplibre", "bin", "python")
# --json runs bounded probes (20 s each at most): the whole run gets
# this long.
JSON_TIMEOUT = 90
COMMAND_TIMEOUT = 20
# The kinds of repair the deck runs; "manual" is text only.
RUNNABLE_KINDS = (
    "dbus_install_extension", "gnome_extension_enable",
    "extension_hot_exit", "extension_reload", "systemctl_user",
    "terminal",
)
KINDS = RUNNABLE_KINDS + ("manual",)


class Doctor:
    """Where the doctor is: `root`, the checkout; `python`, its
    interpreter; `script`, the doctor."""

    def __init__(self, root):
        self.root = Path(root)
        self.python = self.root.joinpath(*PYTHON_REL)
        self.script = self.root.joinpath(*DOCTOR_REL)

    def argv(self, *args):
        return [str(self.python), str(self.script)] + [str(a) for a in args]


def locate(root):
    """The Doctor of the checkout `root`, or None without a checkout,
    its interpreter or the doctor."""
    if root is None:
        return None
    doctor = Doctor(root)
    if not doctor.script.is_file() or not os.access(doctor.python, os.X_OK):
        return None
    return doctor


def _run(doctor, args, timeout):
    """(returncode, stdout, stderr); returncode None when the process
    did not run or timed out."""
    try:
        done = subprocess.run(
            doctor.argv(*args),
            cwd=str(doctor.root),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return None, "", str(exc)
    return done.returncode, done.stdout or "", (done.stderr or "").strip()


def _repair(raw):
    """A repair of the report, or None when it is not one."""
    if not isinstance(raw, dict):
        return None
    rid, kind = raw.get("id"), raw.get("kind")
    if not alerts.valid_id(rid) or kind not in KINDS:
        return None
    repair = {
        "id": rid,
        "kind": kind,
        "label": str(raw.get("label") or rid),
        "command": str(raw.get("command") or ""),
        "sudo": raw.get("sudo") is True,
    }
    if isinstance(raw.get("uuid"), str):
        repair["uuid"] = raw["uuid"]
    if isinstance(raw.get("method"), str):
        repair["method"] = raw["method"]
    argv = raw.get("argv")
    if isinstance(argv, list) and all(
        isinstance(a, list) and all(isinstance(w, str) for w in a)
        for a in argv
    ):
        repair["argv"] = [list(a) for a in argv]
    return repair


def _problem(raw):
    """A problem of the report, or None when it is not one."""
    if not isinstance(raw, dict):
        return None
    pid, group = raw.get("id"), raw.get("group")
    if not alerts.valid_id(pid) or not alerts.valid_id(group):
        return None
    probe_ok = raw.get("probe_ok")
    if probe_ok not in (True, False, None):
        probe_ok = None
    repairs = raw.get("repairs")
    repairs = [
        r
        for r in (
            _repair(x) for x in (repairs if isinstance(repairs, list) else [])
        )
        if r is not None
    ]
    severity = raw.get("severity")
    return {
        "id": pid,
        "group": group,
        "severity": severity if severity in alerts.SEVERITIES else "broken",
        "source": str(raw.get("source") or ""),
        "title": str(raw.get("title") or pid),
        "detail": str(raw.get("detail") or ""),
        "probe_ok": probe_ok,
        "repairs": repairs,
    }


def parse_report(text):
    """(report, None) from the text of --json, or (None, reason). The
    report is {"version", "root", "problems": [problem]} in the doctor's
    order; a problem or a repair that does not read is left out."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, f"doctor --json is not JSON: {exc}"
    if not isinstance(data, dict) or data.get("version") != FORMAT:
        return None, "doctor --json: unknown version"
    raw = data.get("problems")
    if not isinstance(raw, list):
        return None, "doctor --json: no problem list"
    problems = [p for p in (_problem(x) for x in raw) if p is not None]
    return {
        "version": FORMAT,
        "root": str(data.get("root") or ""),
        "problems": problems,
    }, None


def read_report(doctor):
    """(report, None) of `doctor --json`, or (None, reason)."""
    code, out, err = _run(doctor, ["--json"], JSON_TIMEOUT)
    if code != 0:
        return None, f"doctor --json exit {code}: {err[-300:]}"
    return parse_report(out)


def repair_command(doctor, repair_id):
    """(command, None) of a terminal repair, or (None, reason)."""
    code, out, err = _run(
        doctor, ["--repair-command", repair_id], COMMAND_TIMEOUT
    )
    command = out.strip()
    if code != 0 or not command:
        return None, f"doctor --repair-command exit {code}: {err[-300:]}"
    if "pkexec" in command.split():
        return None, "a repair through pkexec is refused"
    return command, None


def terminal_candidates(root, argv):
    """The terminals that may run `argv` from `root`, in the order
    tried: ptyxis, gnome-terminal, kgx, then xterm."""
    root = str(root)
    return [
        ["ptyxis", "--new-window", "--working-directory", root, "--"]
        + argv,
        ["gnome-terminal", "--working-directory", root, "--"] + argv,
        ["kgx", "--working-directory", root, "--"] + argv,
        ["xterm", "-e"] + argv,
    ]


def open_terminal(candidates, cwd):
    """Start the first candidate whose program is on the PATH, in a
    session of its own; its program name, or None when none started."""
    for argv in candidates:
        if shutil.which(argv[0]) is None:
            continue
        try:
            subprocess.Popen(
                argv,
                cwd=str(cwd),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except (OSError, ValueError):
            continue
        return argv[0]
    return None
