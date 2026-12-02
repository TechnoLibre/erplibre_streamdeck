# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The deck's alert book: the problems open now, and the history of
the alerts, kept across restarts.

A problem has a stable id (`[a-z][a-z0-9_.-]{0,63}`, the ids of
ERPLibre's erplibre_home_doctor.py catalogue, or `plugin.<id>` for the
failures of a plugin), a group (the Surveillance key that carries it),
a severity, "broken" or "degraded", and a source: "deck" when a plugin
saw it (Context.report, an ERR flash with a reason, an exception the
kernel caught), "probe" when a probe found it.

report() opens a problem, or resolves it with severity "ok". A history
entry is written when a problem opens, changes severity, and when an
open problem is resolved; a report of the open problem with the same
severity only refreshes it (its message, detail and time), so a poll
that reports on every pass, or two sources that word one problem
differently, write once. With `each_message`, a new message is a new
entry too: the failures of a plugin differ by their reason.
A problem opened with `hold` seconds closes by itself once that long
has passed without a new report, without a history entry: an ERR flash
is an alert for a while, not a state to repair.

A detail keeps its last DETAIL_MAX characters, the end of a traceback
naming the error. The history keeps the HISTORY_MAX newest entries,
oldest first, the detail of each cut to its last HISTORY_DETAIL_MAX.
flush() writes it to `path` (format 1: {"format": 1, "entries":
[entry]}) once it has grown, at most every SAVE_MIN_SEC unless forced,
and outside the book's lock: the kernel calls it from its loop thread,
so a write never holds a key press or a render. A file that does not
read starts an empty history. An entry is
{"time": <seconds since the epoch>, "severity", "probe_id"
(the group), "problem_id", "message", "detail", "source", "plugin"}:
the entry of the ERPLibre Home extension's ShowAlertHistory, plus the
problem id.

Each public method takes the book's own lock: the kernel reaches the
book under its lock, and also without it, from the loop thread, when a
poll's read raises."""

import json
import re
import sys
import threading
import time
from collections import deque

from erplibre_streamdeck import jsonfile

FORMAT = 1
HISTORY_MAX = 200
# How long an ERR flash, or an exception a plugin raised, keeps its
# plugin's Surveillance key lit.
FLASH_HOLD_SEC = 600.0
# The pattern of a problem id and of a group, the one the extension's
# ShowProbeLog accepts as a probe id.
ID_RE = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
SEVERITIES = ("broken", "degraded")
ENTRY_SEVERITIES = ("info", "ok", "degraded", "broken")
MESSAGE_MAX = 512
DETAIL_MAX = 8192
# The detail a history entry keeps, the end of it.
HISTORY_DETAIL_MAX = 2048
# flush() writes the history at most this often, unless forced.
SAVE_MIN_SEC = 5.0


def valid_id(value):
    return isinstance(value, str) and ID_RE.fullmatch(value) is not None


def plugin_problem(plugin_id):
    """The problem id, and group, of a plugin's own failures; None for
    an id the pattern refuses."""
    pid = f"plugin.{plugin_id}"
    return pid if valid_id(pid) else None


def _text(value, limit):
    return str(value or "")[:limit]


def _tail(value, limit):
    text = str(value or "")
    return text[-limit:] if len(text) > limit else text


def _entry(raw):
    """A history entry read from the file, or None when it is not one."""
    if not isinstance(raw, dict):
        return None
    when = raw.get("time")
    if isinstance(when, bool) or not isinstance(when, (int, float)):
        return None
    if raw.get("severity") not in ENTRY_SEVERITIES:
        return None
    if not valid_id(raw.get("probe_id")):
        return None
    problem = raw.get("problem_id")
    return {
        "time": float(when),
        "severity": raw["severity"],
        "probe_id": raw["probe_id"],
        "problem_id": problem if valid_id(problem) else raw["probe_id"],
        "message": _text(raw.get("message"), MESSAGE_MAX),
        "detail": _tail(raw.get("detail"), HISTORY_DETAIL_MAX),
        "source": _text(raw.get("source"), 16),
        "plugin": _text(raw.get("plugin"), 64),
    }


class AlertBook:
    def __init__(self, path=None, clock=None):
        """`path`: the history file, None to keep the history in memory
        only. `clock` gives the wall time of entries and holds,
        time.time read at each call by default."""
        self.path = path
        self.clock = clock or (lambda: time.time())
        # Problem id -> the open problem: id, group, severity, message,
        # detail, title, source, plugin, since, last, until (the wall
        # time its hold ends, None without one).
        self.open = {}
        self.history = deque(maxlen=HISTORY_MAX)
        # Group of each id a report named with one: a later report of
        # the id without a group lands in the same key.
        self.groups = {}
        # Group -> wall time of its last probe report, ok or not.
        self.probed = {}
        # Counts the changes a reader may redraw on.
        self.revision = 0
        self._save_failed = False
        # The history has entries flush() has not written yet.
        self._dirty = False
        self._saved_at = float("-inf")
        self._lock = threading.RLock()
        # One write at a time, taken without the book's lock.
        self._save_lock = threading.Lock()
        self.load()

    # -- the file

    def load(self):
        if self.path is None:
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            return
        entries = data.get("entries")
        for raw in entries if isinstance(entries, list) else []:
            entry = _entry(raw)
            if entry is not None:
                self.history.append(entry)

    def flush(self, force=False):
        """Write the history when it has new entries and SAVE_MIN_SEC
        has passed since the last write, or now with `force`. The
        entries are copied under the book's lock and written outside
        it. A failure is journaled once until a write succeeds again,
        and never raises."""
        if self.path is None:
            return
        with self._lock:
            now = time.monotonic()
            if not self._dirty or (
                not force and now - self._saved_at < SAVE_MIN_SEC
            ):
                return
            entries = list(self.history)
            self._dirty = False
            self._saved_at = now
        with self._save_lock:
            self._write(entries)

    def _write(self, entries):
        try:
            jsonfile.write_atomic(
                self.path,
                {"format": FORMAT, "entries": entries},
                indent=None,
            )
        except (OSError, TypeError, ValueError) as exc:
            if not self._save_failed:
                print(
                    f"[erplibre-home] kernel: alert history not written: "
                    f"{exc!r}",
                    file=sys.stderr,
                    flush=True,
                )
            self._save_failed = True
            return
        self._save_failed = False

    # -- reports

    def _append(self, problem, severity, message, detail):
        self.history.append(
            {
                "time": float(self.clock()),
                "severity": severity,
                "probe_id": problem["group"],
                "problem_id": problem["id"],
                "message": message,
                "detail": _tail(detail, HISTORY_DETAIL_MAX),
                "source": problem["source"],
                "plugin": problem["plugin"],
            }
        )
        self.revision += 1
        self._dirty = True

    def report(
        self,
        problem_id,
        severity,
        message="",
        detail="",
        group=None,
        source="deck",
        plugin="",
        title="",
        hold=None,
        each_message=False,
    ):
        """Open, refresh or resolve (severity "ok") `problem_id`; True
        when what a reader shows changed. An id or a group the pattern
        refuses, or an unknown severity, raises ValueError."""
        with self._lock:
            return self._report(
                problem_id, severity, message, detail, group, source,
                plugin, title, hold, each_message,
            )

    def _report(self, problem_id, severity, message, detail, group,
                source, plugin, title, hold, each_message):
        if not valid_id(problem_id):
            raise ValueError(f"bad problem id {problem_id!r}")
        if group is not None and not valid_id(group):
            raise ValueError(f"bad group {group!r}")
        if severity not in SEVERITIES + ("ok",):
            raise ValueError(f"bad severity {severity!r}")
        now = float(self.clock())
        if group is not None:
            self.groups[problem_id] = group
        group = self.groups.get(problem_id, problem_id)
        if source == "probe":
            if group not in self.probed:
                # A group probed for the first time leaves "never
                # probed": a reader redraws it.
                self.revision += 1
            self.probed[group] = now
        message = " ".join(_text(message, MESSAGE_MAX).split())
        detail = _tail(detail, DETAIL_MAX)
        current = self.open.get(problem_id)
        if severity == "ok":
            if current is None:
                return False
            del self.open[problem_id]
            resolved = dict(current, source=source, plugin=plugin)
            self._append(resolved, "ok", current["title"] or message, "")
            return True
        if (
            current is not None
            and current["severity"] == severity
            and (current["message"] == message or not each_message)
        ):
            current["last"] = now
            current["until"] = None if hold is None else now + hold
            current["message"] = message or current["message"]
            current["detail"] = detail or current["detail"]
            current["title"] = _text(title, MESSAGE_MAX) or current["title"]
            return False
        problem = {
            "id": problem_id,
            "group": group,
            "severity": severity,
            "message": message,
            "detail": detail,
            "title": _text(title, MESSAGE_MAX) or message,
            "source": source,
            "plugin": plugin,
            "since": now if current is None else current["since"],
            "last": now,
            "until": None if hold is None else now + hold,
        }
        self.open[problem_id] = problem
        self._append(problem, severity, message, detail)
        return True

    def expire(self):
        """Close the problems whose hold has ended; True when one did."""
        with self._lock:
            return self._expire()

    def _expire(self):
        now = float(self.clock())
        gone = [
            pid
            for pid, p in self.open.items()
            if p["until"] is not None and p["until"] <= now
        ]
        for pid in gone:
            del self.open[pid]
        if gone:
            self.revision += 1
        return bool(gone)

    def snapshot(self):
        """{"open": {id: problem}, "history": [entry], newest first,
        "probed": {group: wall time}, "revision"}: copies a reader may
        keep."""
        with self._lock:
            self._expire()
            return self._copy()

    def _copy(self):
        return {
            "open": {pid: dict(p) for pid, p in self.open.items()},
            "history": [dict(e) for e in reversed(self.history)],
            "probed": dict(self.probed),
            "revision": self.revision,
        }
