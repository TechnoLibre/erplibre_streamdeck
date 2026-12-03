# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Info: the INFO home button and the page that tells which deck
program runs, the state of the ERPLibre Home extension, the ERPLibre
checkout and the system.

Page "info": BACK on key 0, then one key per item of ITEMS, in that
order; MORE (ui/pager.py) pages through the items a deck has no room
for. Each key carries two or three short lines:

- DECK: the deck's contract version (CONTRACT_VERSION), the short commit
  of this repository read from its .git without git (short_commit), and
  HOT while the hot reload watcher runs (hot_reload.watcher_enabled), so
  the code of the working tree is the code running. Without the watcher,
  a commit that differs from the one read at setup reads RESTART, in
  orange: the running code is older than the checkout.
- EXT: the extension's GNOME state, from `gnome-extensions info` (ON,
  OFF, ERROR, OUTDATED, ABSENT, `?` without an answer), and on a third
  line its metadata version and the version of the CONTRACT.md its Path
  holds (`v1 c1.7`); instead NEED <version> when that contract is older
  than dbus.EXTENSION_CONTRACT (French MIN, so `MIN 1.10` holds on one
  line of a key), `c<have>≠<need>` when it has a newer MAJOR (no space,
  so `c2.0≠1.10` holds too), NO D-BUS when the kernel's last check
  found its D-Bus object missing. Coloured like a Surveillance group:
  dim green, orange (an older contract, no D-Bus object), red (not
  running).
- SHELL EXT: every installed GNOME Shell extension, from
  `gnome-extensions list --details` (parse_extension_list): the number
  ON (active) and, on the last line, the number in ERROR or OUT OF
  DATE when there is one, red, else the number OFF (every other one).
  Orange while one is enabled but not active, dim green otherwise. A
  press opens the page "info_extensions".
- ERPLIBRE: the checkout's release and Odoo version (read_erplibre),
  under paths.REPO_ROOT; N/A for a file absent or no checkout.
- GNOME: GNOME Shell's version (`gnome-shell --version`, read until it
  answers, then kept) and the session type ($XDG_SESSION_TYPE).
- KERNEL: the kernel release (os.uname), cut at its second "-", or at
  its first when that is still too long (kernel_short).
- UPTIME: from /proc/uptime, its day unit translated.
- LOAD: the 1-minute load from /proc/loadavg and the CPU count, orange
  from one runnable task per CPU, red from two.
- PROBLEMS: the number of problems open in the alert book, coloured by
  the worst; a press opens the Surveillance page when a plugin declares
  it. The other item keys do nothing.

Page "info_extensions": BACK on key 0 (back to "info"), then one key
per installed extension, enabled first, then by name (sort_extensions),
MORE paging the ones the deck has no room for. Each key shows the
extension's Name on two lines at most (ui/text.wrap_button_label) and
its state on the last (extension_state): dim green when active, grey
when disabled (even in ERROR or OUT OF DATE), red in ERROR or OUT OF
DATE while enabled, orange otherwise (enabled but not active, a
transient state). Without a list one key says why:
N/A when it cannot be read, NONE when it is empty. A press on an
extension opens the page "info_extension" for the extension the key
shows at the press, kept by its uuid (`state().ext_uuid`).

Page "info_extension": BACK on key 0 (back to the list), the
extension's key as the list shows it, then ENABLE or DISABLE after its
Enabled field, then PREFS when the extension has preferences (a
`prefs.js` in its Path, the file GNOME Shell looks for). Each runs
`gnome-extensions enable|disable|prefs <uuid>` as a job, away from the
lock, with the same timeout and locale as the reads, and flashes OK or
ERR; enable and disable read the list again in the same job, so the
page shows the new state at once. GNOME's extension service shows one
preferences window at a time and refuses a second one (PREFS_OPEN):
the job then focuses the window already open (focus_prefs_window), the
PREFS key reads PREFS OPEN in orange for PREFS_OPEN_SEC instead of ERR,
and one journal line says to close that window first. Disabling
ERPLibre Home itself, or one of its hot reload copies (own_extension),
takes away the deck's D-Bus features: its first press only arms the
key, which reads DISABLE SURE?, and a second press within CONFIRM_SEC
disables; any other key, or the delay running out, disarms it. Once a
read lists the extension no more, the page leaves for the list. Under
EXTENSION_MIN_KEYS keys the page says the deck is too small.

A poll reads every item but PROBLEMS each POLL_SEC while any of the
three pages shows, away from the lock; its commands run with a timeout and
LC_ALL=C.UTF-8, so `gnome-extensions` names its fields in English.
A failed read is written once while it repeats (RepeatLog). The page
renders from state().data, the last read, None before the first: each
item then shows "…", and the extensions page one key "…". PROBLEMS
and the D-Bus check are read at render;
a page tick redraws when the alert book changes.

PROC_DIR, ENVIRON (None: os.environ), UNAME and CPU_COUNT are the
sources of the system reads, looked up at each read."""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from erplibre_streamdeck import CONTRACT_VERSION, hot_reload, paths
from erplibre_streamdeck import dbus as dbus_mod
from erplibre_streamdeck.plugin import (
    PLUGIN_API, HomeButton, KeyFace, Page, Plugin, Poll, RepeatLog,
)
from erplibre_streamdeck.ui import colors, pager, problems, render, text

PAGE = "info"
EXTENSIONS_PAGE = "info_extensions"
EXTENSION_PAGE = "info_extension"
SURVEILLANCE = "surveillance"
ITEMS = (
    "deck", "ext", "extensions", "erplibre", "gnome", "kernel", "uptime",
    "load", "problems",
)
POLL_SEC = 5.0
TICK_SEC = 2.0
COMMAND_TIMEOUT_SEC = 5
# The longest line a key shows, in characters.
LINE_CHARS = 9
# The extension page needs BACK, its face, the toggle and PREFS.
EXTENSION_MIN_KEYS = 4
# How long an armed DISABLE of ERPLibre Home waits for its second press.
CONFIRM_SEC = 5.0
# How long the PREFS key reads PREFS OPEN after GNOME refused a second
# preferences window.
PREFS_OPEN_SEC = 4.0
# The error of GNOME's extension service (extensionsService.js) while
# it shows a preferences window: a literal it does not translate.
PREFS_ALREADY_SHOWN = "Already showing a prefs dialog"
# The wm_class of that window: the service's application id.
PREFS_WM_CLASS = "org.gnome.Shell.Extensions"
# The outcomes of run_extension_command.
DONE, FAILED, PREFS_OPEN = "done", "failed", "prefs open"
# The uuid prefix of the hot reload copies of ERPLibre Home, the
# extension's RELOAD_UUID_PREFIX: each copy serves the same D-Bus
# object.
RELOAD_UUID_PREFIX = "erplibre-home-reload-"
SHORT_COMMIT = 7
WAITING = "…"

PROC_DIR = Path("/proc")
ENVIRON = None
UNAME = os.uname
CPU_COUNT = os.cpu_count

# `gnome-extensions info` State values: the word the key shows and the
# state it reads as. GNOME 45 and later say ACTIVE and INACTIVE, older
# ones ENABLED and DISABLED; a transient state reads unknown and shows
# its EXT_TRANSIENT word (state_word).
EXT_STATES = {
    "ACTIVE": ("ON", "ok"),
    "ENABLED": ("ON", "ok"),
    "INACTIVE": ("OFF", "broken"),
    "DISABLED": ("OFF", "broken"),
    "INITIALIZED": ("OFF", "broken"),
    "ERROR": ("ERROR", "broken"),
    "OUT OF DATE": ("OUTDATED", "broken"),
}
# The word of each transient State, old and new spelling: the raw
# names are wider than a key at its font ("DOWNLOADING" cut to nine
# characters is 84 px on a 72 px key), so each gets a short word.
EXT_TRANSIENT = {
    "ACTIVATING": "STARTING", "ENABLING": "STARTING",
    "DEACTIVATING": "STOPPING", "DISABLING": "STOPPING",
    "DOWNLOADING": "LOADING", "UNINSTALLED": "REMOVED",
    "UNKNOWN": "UNKNOWN",
}
# The characters a State outside both tables keeps, with its "…":
# eight letters of the key's font stay within its width.
STATE_CHARS = 8
# The State values a list entry reads as broken, and as disabled when
# the extension is not enabled; any other state of a not active
# extension reads as degraded (extension_state).
EXT_BROKEN = ("ERROR", "OUT OF DATE")
EXT_IDLE = ("INACTIVE", "DISABLED", "INITIALIZED")
# The `Key:` fields of a `gnome-extensions list --details` entry, and
# the name each takes in parse_extension_list's dicts.
LIST_FIELDS = {
    "Name": "name", "Description": "description", "Path": "path",
    "URL": "url", "Version": "version", "Enabled": "enabled",
    "State": "state",
}
CONTRACT_LINE = re.compile(
    r"^\*\*Contract version: (\d+\.\d+)\*\*$", re.MULTILINE
)
SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
ERPLIBRE_ODOO = re.compile(r"odoo(\d+\.\d+)_")
SHELL_VERSION = re.compile(r"(\d+(?:\.[0-9A-Za-z]+)*)\s*$")


def _log(msg):
    """Context.log's line, for the poll's read, which has no Context."""
    print(f"[erplibre-home] info: {msg}", file=sys.stderr, flush=True)


class _Runtime:
    """What the poll's read keeps between passes without a Context: the
    commit read at setup, GNOME Shell's version once a read gives one
    (None until then, so a failed read is tried again on the next
    pass), and the read's journal. setup() resets it from
    Kernel.__init__, before the loop thread exists; only the loop thread
    uses it afterwards."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.started = None
        self.shell = None
        self.log = RepeatLog(_log, "Info")


_RT = _Runtime()


def _environ():
    return os.environ if ENVIRON is None else ENVIRON


# ------------------------------------------------------------------ reads


def _first_line(path):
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
    line = _first_line(dot)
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


def short_commit(repo, chars=SHORT_COMMIT):
    """The first `chars` hex digits of the commit HEAD names in the clone
    `repo`, read from its files: HEAD itself when detached, else the ref
    it points to, as a loose ref file or a line of packed-refs, looked
    up in the git directory and then in its common directory (a
    worktree's `commondir`). None when any of these is missing or not a
    commit id."""
    gd = git_dir(repo)
    if gd is None:
        return None
    head = _first_line(gd / "HEAD")
    if head is None:
        return None
    sha = head
    if head.startswith("ref:"):
        ref = head[len("ref:"):].strip()
        bases = [gd]
        common = _first_line(gd / "commondir")
        if common:
            path = Path(common)
            bases.append(path if path.is_absolute() else gd / path)
        sha = None
        for base in bases:
            sha = _first_line(base / ref)
            if sha:
                break
        else:
            for base in bases:
                sha = _packed_ref(base / "packed-refs", ref)
                if sha:
                    break
    if not sha or not SHA.fullmatch(sha):
        return None
    return sha[:chars]


def parse_contract_version(text):
    """The version of the `**Contract version: X.Y**` line of a
    CONTRACT.md text; None without exactly one."""
    found = CONTRACT_LINE.findall(text or "")
    return found[0] if len(found) == 1 else None


def version_tuple(version):
    """"1.7" as (1, 7); None for anything that is not MAJOR.MINOR."""
    if not isinstance(version, str) or not re.fullmatch(
        r"\d+\.\d+", version
    ):
        return None
    major, minor = version.split(".")
    return int(major), int(minor)


def contract_newer(have, need=None):
    """True when the contract `have` has a newer MAJOR than `need`
    (dbus.EXTENSION_CONTRACT by default): a mismatch the deck cannot
    fix by asking for an update."""
    have = version_tuple(have)
    need = version_tuple(need or dbus_mod.EXTENSION_CONTRACT)
    return have is not None and need is not None and have[0] > need[0]


def contract_mismatch(have, need=None):
    """True when the contract `have` does not give what `need` states
    (dbus.EXTENSION_CONTRACT by default): another MAJOR, or an older
    MINOR. An unknown version is no mismatch: nothing says so."""
    have = version_tuple(have)
    need = version_tuple(need or dbus_mod.EXTENSION_CONTRACT)
    if have is None or need is None:
        return False
    return have[0] != need[0] or have[1] < need[1]


def parse_extension_info(text):
    """The fields of `gnome-extensions info` (run under LC_ALL=C) as
    {"state", "version", "path", "enabled"}, each None when missing:
    `Key: value` lines after the uuid line."""
    fields = {}
    for line in (text or "").splitlines():
        key, sep, value = line.strip().partition(":")
        if sep and key and value.strip():
            fields.setdefault(key.strip(), value.strip())
    enabled = fields.get("Enabled")
    return {
        "state": fields.get("State", "").upper() or None,
        "version": fields.get("Version"),
        "path": fields.get("Path"),
        "enabled": None if enabled is None else enabled.lower() == "yes",
    }


def parse_extension_list(text):
    """The entries of `gnome-extensions list --details` (run under
    LC_ALL=C), in their order, as dicts {"uuid", "name", "description",
    "path", "url", "version", "enabled", "state"}.

    An entry starts on a line at column 0 holding one word, its uuid;
    the indented `Key: value` lines below it fill its fields, split at
    the first ":", and a key seen twice keeps its first value. A
    multi-line Description goes on at column 0 and may hold blank or
    indented lines, so any line that is not a known key continues the
    field above it. A one-word line inside an entry therefore starts a
    new one only when it follows a blank line, as the tool separates
    its entries, and is followed by the first field the tool prints
    (`Name:`, `Description:` when the name is missing) or ends the
    text; a description's last paragraph is followed by `Path:`. A
    missing field is None, but "name", which falls back to the uuid;
    "enabled" is a bool (`Yes`) and "state" upper case."""
    lines = (text or "").splitlines()
    entries = []
    current = None
    last = None
    after_blank = True
    for i, line in enumerate(lines):
        if not line.strip():
            after_blank = True
            continue
        word = line.strip()
        if (
            not line[0].isspace()
            and len(word.split()) == 1
            and not word.endswith(":")
            and (current is None or (
                after_blank and _opens_entry(lines[i + 1:])
            ))
        ):
            current = {"uuid": word}
            entries.append(current)
            last = None
            after_blank = False
            continue
        after_blank = False
        if current is None:
            continue
        key, sep, value = word.partition(":")
        field = LIST_FIELDS.get(key.strip()) if sep else None
        if line[0].isspace() and field:
            last = None
            if value.strip() and field not in current:
                current[field] = value.strip()
                last = field
        elif last:
            current[last] += "\n" + word
    out = []
    for entry in entries:
        enabled = entry.get("enabled")
        out.append({
            "uuid": entry["uuid"],
            "name": entry.get("name") or entry["uuid"],
            "description": entry.get("description"),
            "path": entry.get("path"),
            "url": entry.get("url"),
            "version": entry.get("version"),
            "enabled": None if enabled is None else enabled.lower() == "yes",
            "state": entry["state"].upper() if entry.get("state") else None,
        })
    return out


def _opens_entry(rest):
    """Whether the lines `rest` after a one-word line make it a uuid:
    they are empty or start with an indented `Name:` or `Description:`
    line, the first field of an entry."""
    for line in rest:
        if line.strip():
            return line[0].isspace() and line.strip().partition(":")[0] in (
                "Name", "Description",
            )
    return True


def sort_extensions(extensions):
    """`extensions` (parse_extension_list's entries) enabled first, then
    by name ignoring case, then by uuid."""
    return sorted(extensions, key=lambda e: (
        e["enabled"] is not True, e["name"].casefold(), e["uuid"],
    ))


def _command(argv, log):
    """subprocess.run of `argv` with COMMAND_TIMEOUT_SEC and
    LC_ALL=C.UTF-8; None after writing why when it cannot run."""
    try:
        return subprocess.run(
            argv, capture_output=True, text=True,
            timeout=COMMAND_TIMEOUT_SEC,
            env=dict(os.environ, LC_ALL="C.UTF-8"),
        )
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        log(f"{argv[0]} failed: {exc!r}")
        return None


def read_extension(log):
    """{"status": "found" | "absent" | "unknown", "state", "version",
    "contract"} of the ERPLibre Home extension, from `gnome-extensions
    info` and the CONTRACT.md of the directory it names. "absent" is
    GNOME's answer that no such extension exists; "unknown" a missing
    tool or a failed run, written through `log`."""
    out = {"status": "unknown", "state": None, "version": None,
           "contract": None}
    if shutil.which("gnome-extensions") is None:
        log("gnome-extensions not found")
        return out
    done = _command(
        ["gnome-extensions", "info", dbus_mod.EXTENSION_UUID], log
    )
    if done is None:
        return out
    if done.returncode != 0:
        said = f"{done.stdout} {done.stderr}"
        if "doesn't exist" in said or "does not exist" in said:
            return dict(out, status="absent")
        log(
            f"gnome-extensions info exit {done.returncode}: "
            f"{(done.stderr or done.stdout).strip()}"
        )
        return out
    info = parse_extension_info(done.stdout)
    contract = None
    if info["path"]:
        try:
            text = (Path(info["path"]) / "CONTRACT.md").read_text(
                encoding="utf-8", errors="replace"
            )
        except OSError:
            text = ""
        contract = parse_contract_version(text)
    return dict(
        out, status="found", state=info["state"],
        version=info["version"], contract=contract,
    )


def has_prefs(ext):
    """Whether the list entry `ext` has preferences: its Path holds a
    `prefs.js`, the file GNOME Shell reads them from."""
    return bool(ext["path"]) and (Path(ext["path"]) / "prefs.js").is_file()


def own_extension(uuid):
    """Whether `uuid` is ERPLibre Home or one of its hot reload copies,
    whose D-Bus object the deck calls."""
    return uuid == dbus_mod.EXTENSION_UUID or uuid.startswith(
        RELOAD_UUID_PREFIX
    )


def read_extensions(log):
    """Every installed extension, from `gnome-extensions list
    --details`, sorted by sort_extensions, each with "prefs"
    (has_prefs); None when the command is missing or fails. A failure
    is written through `log`; a missing tool is not, read_extension
    writes it in the same pass."""
    if shutil.which("gnome-extensions") is None:
        return None
    done = _command(["gnome-extensions", "list", "--details"], log)
    if done is None:
        return None
    if done.returncode != 0:
        log(
            f"gnome-extensions list exit {done.returncode}: "
            f"{(done.stderr or done.stdout).strip()}"
        )
        return None
    return sort_extensions([
        dict(ext, prefs=has_prefs(ext))
        for ext in parse_extension_list(done.stdout)
    ])


def run_extension_command(verb, uuid, log):
    """`gnome-extensions <verb> <uuid>` (enable, disable or prefs), with
    COMMAND_TIMEOUT_SEC and LC_ALL=C.UTF-8: DONE when it exits 0,
    PREFS_OPEN when prefs fails with PREFS_ALREADY_SHOWN, which the
    service writes in English under any locale, FAILED otherwise. A
    failure is written through `log`, but PREFS_OPEN, which the caller
    explains. A uuid that reads as an option is refused before anything
    runs."""
    if verb not in ("enable", "disable", "prefs") or uuid.startswith("-"):
        log(f"gnome-extensions {verb} refused: {uuid!r}")
        return FAILED
    done = _command(["gnome-extensions", verb, uuid], log)
    if done is None:
        return FAILED
    if done.returncode != 0:
        said = f"{done.stdout} {done.stderr}"
        if verb == "prefs" and PREFS_ALREADY_SHOWN in said:
            return PREFS_OPEN
        log(
            f"gnome-extensions {verb} {uuid} exit {done.returncode}: "
            f"{(done.stderr or done.stdout).strip()}"
        )
        return FAILED
    return DONE


def focus_prefs_window(dbus):
    """Focus the preferences window of GNOME's extension service, the
    first of the extension's ListWindows whose wm_class is
    PREFS_WM_CLASS; True once FocusWindowById answers true. False when
    the answer is missing or unreadable, or lists no such window:
    ListWindows keeps only normal windows outside the taskbar's skip
    list, which leaves out one opened as a dialog of another window.
    Runs as a job, outside the lock: only `dbus`."""
    try:
        r = dbus.call("ListWindows", timeout=2)
        windows = json.loads(r.string or "null")
    except ValueError:
        return False
    if not isinstance(windows, list):
        return False
    for w in windows:
        if not isinstance(w, dict) or not w.get("id"):
            continue
        if str(w.get("wm_class") or "").casefold() == (
            PREFS_WM_CLASS.casefold()
        ):
            return dbus.call(
                "FocusWindowById", str(w["id"]), timeout=2
            ).true
    return False


def read_shell_version(log):
    """GNOME Shell's version from `gnome-shell --version` ("GNOME Shell
    47.3"), or None."""
    if shutil.which("gnome-shell") is None:
        return None
    done = _command(["gnome-shell", "--version"], log)
    if done is None:
        return None
    found = SHELL_VERSION.search((done.stdout or "").strip())
    if done.returncode != 0 or not found:
        log(f"gnome-shell --version unreadable: {done.stdout.strip()}")
        return None
    return found.group(1)


def read_erplibre(root=None):
    """{"erplibre", "odoo"} of the checkout `root` (paths.REPO_ROOT by
    default): the release of .erplibre-semver-version, and the Odoo
    version of .odoo-version or, without it, the one .erplibre-version
    starts with (`odoo18.0_python3.12.16` reads 18.0). Each is None for
    a file missing or no checkout."""
    root = paths.REPO_ROOT if root is None else root
    if root is None:
        return {"erplibre": None, "odoo": None}
    root = Path(root)
    odoo = _first_line(root / ".odoo-version")
    if odoo is None:
        found = ERPLIBRE_ODOO.match(
            _first_line(root / ".erplibre-version") or ""
        )
        odoo = found.group(1) if found else None
    return {
        "erplibre": _first_line(root / ".erplibre-semver-version"),
        "odoo": odoo,
    }


def read_system(log):
    """{"kernel", "session", "uptime" (seconds), "load" (1, 5, 15 min),
    "cpus"}; each None when unreadable."""
    environ = _environ()
    out = {"kernel": None, "session": None, "uptime": None, "load": None,
           "cpus": None}
    try:
        out["kernel"] = UNAME().release or None
    except (OSError, AttributeError) as exc:
        log(f"uname failed: {exc!r}")
    out["session"] = environ.get("XDG_SESSION_TYPE") or None
    try:
        out["uptime"] = float(
            (PROC_DIR / "uptime").read_text().split()[0]
        )
    except (OSError, ValueError, IndexError) as exc:
        log(f"uptime unreadable: {exc!r}")
    try:
        out["load"] = [
            float(v) for v in
            (PROC_DIR / "loadavg").read_text().split()[:3]
        ]
    except (OSError, ValueError) as exc:
        log(f"load unreadable: {exc!r}")
    out["cpus"] = CPU_COUNT() or None
    return out


def read_deck():
    """{"contract", "commit", "started", "hot"}: the commit of
    paths.DECK_DIR now and at setup, and whether the hot reload watcher
    runs."""
    return {
        "contract": CONTRACT_VERSION,
        "commit": short_commit(paths.DECK_DIR),
        "started": _RT.started,
        "hot": hot_reload.watcher_enabled(_environ()),
    }


def _read():
    """The poll's read: every item but PROBLEMS."""
    with _RT.log.watch() as log:
        if _RT.shell is None:
            _RT.shell = read_shell_version(log)
        return {
            "deck": read_deck(),
            "ext": read_extension(log),
            "extensions": read_extensions(log),
            "erplibre": read_erplibre(),
            "shell": _RT.shell,
            "system": read_system(log),
        }


def _store(ctx, data):
    st = ctx.state()
    changed = data != st.data
    st.data = data
    return changed


def _shown(ctx):
    return ctx.page in (PAGE, EXTENSIONS_PAGE, EXTENSION_PAGE) and bool(
        ctx.keys
    )


# ------------------------------------------------------------------ faces


def _cut(text, chars=LINE_CHARS):
    text = str(text)
    return text if len(text) <= chars else text[: chars - 1] + "…"


def kernel_short(release):
    """A kernel release cut at its second "-" ("6.1.0-13-amd64" reads
    "6.1.0-13"), or at its first, the upstream version, when that is
    still longer than LINE_CHARS ("6.11.4-301.fc41.x86_64" reads
    "6.11.4")."""
    parts = release.split("-")
    short = "-".join(parts[:2])
    return short if len(short) <= LINE_CHARS else parts[0]


def duration(seconds, t=str):
    """A short duration: "45m", "5h 12m", "3d 4h"; the day unit goes
    through `t` (the label "d")."""
    minutes = max(0, int(seconds)) // 60
    days, hours, minutes = minutes // 1440, minutes // 60 % 24, minutes % 60
    if days:
        return f"{days}{t('d')} {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def load_state(load1, cpus):
    """"ok" under one runnable task per CPU, "degraded" under two,
    "broken" from two."""
    share = load1 / max(1, cpus or 1)
    if share >= 2:
        return "broken"
    if share >= 1:
        return "degraded"
    return "ok"


def _face(color, *lines):
    return KeyFace(color, "\n".join(_cut(line) for line in lines if line))


def deck_face(ctx, deck):
    t = ctx.t
    title = f"{t('DECK')} {deck['contract']}"
    commit = deck["commit"] or t("N/A")
    if deck["hot"]:
        return _face(colors.INFO_ITEM, title, commit, t("HOT"))
    moved = deck["commit"] and deck["started"]
    if moved and deck["commit"] != deck["started"]:
        return _face(colors.SURV_DEGRADED, title, commit, t("RESTART"))
    return _face(colors.INFO_ITEM, title, commit)


def state_word(state):
    """The word a key shows for a GNOME State outside EXT_STATES: its
    EXT_TRANSIENT word, else the State cut to STATE_CHARS."""
    return EXT_TRANSIENT.get(state) or _cut(state, STATE_CHARS)


def ext_state(ext, dbus_ok):
    """(word, state) of the extension's key: the word of its GNOME state
    and "ok", "degraded", "broken" or "unknown"."""
    if ext["status"] == "absent":
        return "ABSENT", "broken"
    if ext["status"] != "found" or not ext["state"]:
        return "?", "ok" if dbus_ok else "unknown"
    word, state = EXT_STATES.get(
        ext["state"], (state_word(ext["state"]), "unknown")
    )
    if state == "ok" and (
        not dbus_ok or contract_mismatch(ext["contract"])
    ):
        state = "degraded"
    return word, state


def ext_face(ctx, ext, dbus_ok):
    t = ctx.t
    word, state = ext_state(ext, dbus_ok)
    if ext["status"] == "absent":
        detail = ""
    elif contract_newer(ext["contract"]):
        detail = f"c{ext['contract']}≠{dbus_mod.EXTENSION_CONTRACT}"
    elif contract_mismatch(ext["contract"]):
        detail = f"{t('NEED')} {dbus_mod.EXTENSION_CONTRACT}"
    elif not dbus_ok:
        detail = t("NO D-BUS")
    elif ext["version"] or ext["contract"]:
        detail = f"v{ext['version'] or '?'} c{ext['contract'] or '?'}"
    else:
        detail = ""
    return _face(problems.state_color(state), t("EXT"), t(word), detail)


def extension_state(ext):
    """(word, state) of one list entry: the word its key shows and
    "ok" (active), "off" (disabled, whatever its State),
    "broken" (ERROR or OUT OF DATE while enabled or of unknown Enabled),
    "degraded" (enabled but not active, or a transient state) or
    "unknown" (no State)."""
    state = ext["state"]
    if state is None:
        return "?", "unknown"
    word, ext_ok = EXT_STATES.get(state, (state_word(state), None))
    if state in EXT_BROKEN:
        # GNOME reports OUT OF DATE, or a past ERROR, for an extension
        # that is turned off too: it reads as off, grey, so extensions
        # nobody runs do not keep SHELL EXT red.
        return word, "off" if ext["enabled"] is False else "broken"
    if ext_ok == "ok":
        return word, "ok"
    if state in EXT_IDLE and ext["enabled"] is not True:
        return word, "off"
    return word, "degraded"


def extension_color(state):
    """The colour of an extension_state() state: a Surveillance colour,
    grey for "off"."""
    if state == "off":
        return colors.INFO_EXT_OFF
    return problems.state_color(state)


def extensions_face(ctx, extensions):
    """The SHELL EXT item: the number ON, then the number in ERROR or
    OUT OF DATE, red, when there is one, else the number OFF; orange
    while one is enabled but not active. N/A when the list could not
    be read."""
    t = ctx.t
    if extensions is None:
        return _face(colors.INFO_NA, t("SHELL EXT"), t("N/A"))
    states = [extension_state(ext)[1] for ext in extensions]
    on = states.count("ok")
    broken = states.count("broken")
    if broken:
        color = problems.state_color("broken")
        last = t("{n} ERROR").format(n=broken)
    else:
        color = problems.state_color(
            "degraded" if "degraded" in states else "ok"
        )
        last = t("{n} OFF").format(n=len(states) - on)
    return _face(color, t("SHELL EXT"), t("{n} ON").format(n=on), last)


def extension_face(ctx, ext):
    """One key of the extensions page: the Name on two lines at most,
    its state word on the last."""
    word, state = extension_state(ext)
    name = text.wrap_button_label(ext["name"], LINE_CHARS, 2)
    return _face(extension_color(state), *name.split("\n"), ctx.t(word))


def erplibre_face(ctx, erp):
    t = ctx.t
    if not erp["erplibre"] and not erp["odoo"]:
        return _face(colors.INFO_NA, t("ERPLIBRE"), t("N/A"))
    return _face(
        colors.INFO_ITEM, t("ERPLIBRE"), erp["erplibre"] or t("N/A"),
        f"{t('ODOO')} {erp['odoo'] or t('N/A')}",
    )


def gnome_face(ctx, shell, session):
    t = ctx.t
    color = colors.INFO_ITEM if shell else colors.INFO_NA
    return _face(
        color, t("GNOME"), shell or t("N/A"), (session or "").upper()
    )


def problems_face(ctx, snapshot):
    worst = problems.worst(p["severity"] for p in snapshot["open"].values())
    color = problems.state_color(worst or "ok")
    return _face(color, ctx.t("PROBLEMS"), str(len(snapshot["open"])))


def item_face(ctx, item, data):
    """The KeyFace of `item` from the poll's `data` (None before the
    first read); PROBLEMS reads the alert book and EXT the kernel's
    D-Bus check now."""
    t = ctx.t
    if item == "problems":
        return problems_face(ctx, ctx.alerts())
    titles = {
        "deck": "DECK", "ext": "EXT", "extensions": "SHELL EXT",
        "erplibre": "ERPLIBRE",
        "gnome": "GNOME", "kernel": "KERNEL", "uptime": "UPTIME",
        "load": "LOAD",
    }
    if data is None:
        return _face(colors.INFO_NA, t(titles[item]), WAITING)
    system = data["system"]
    if item == "deck":
        return deck_face(ctx, data["deck"])
    if item == "ext":
        return ext_face(ctx, data["ext"], ctx.dbus_ok)
    if item == "extensions":
        return extensions_face(ctx, data["extensions"])
    if item == "erplibre":
        return erplibre_face(ctx, data["erplibre"])
    if item == "gnome":
        return gnome_face(ctx, data["shell"], system["session"])
    if item == "kernel" and system["kernel"]:
        return _face(
            colors.INFO_ITEM, t("KERNEL"), kernel_short(system["kernel"])
        )
    if item == "uptime" and system["uptime"] is not None:
        return _face(
            colors.INFO_ITEM, t("UPTIME"), duration(system["uptime"], t)
        )
    if item == "load" and system["load"]:
        load1, cpus = system["load"][0], system["cpus"]
        state = load_state(load1, cpus)
        color = colors.INFO_ITEM if state == "ok" else (
            problems.state_color(state)
        )
        return _face(
            color, t("LOAD"), f"{load1:.2f}",
            f"{cpus} {t('CPU')}" if cpus else "",
        )
    return _face(colors.INFO_NA, t(titles[item]), t("N/A"))


# ------------------------------------------------------------------ page


def _keys(geo):
    if geo.total_keys < 3:
        return None
    return {"back": 0, "slots": list(range(1, geo.total_keys))}


def _render(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    st = ctx.state()
    st.revision = ctx.alerts()["revision"]
    keys, more, first, index, pages = pager.paging(
        len(ITEMS), k["slots"], st.offset
    )
    st.offset = first
    faces = {k["back"]: KeyFace(colors.BACK, ctx.t("BACK"))}
    if more is not None:
        faces[more] = KeyFace(
            colors.MORE, f"{ctx.t('MORE')}\n{index + 1}/{pages}"
        )
    for key, item in zip(keys, ITEMS[first:]):
        faces[key] = item_face(ctx, item, st.data)
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _handle(ctx, key):
    k = ctx.keys
    if not k or key == k["back"]:
        ctx.home()
        return
    st = ctx.state()
    keys, more, first, _, _ = pager.paging(
        len(ITEMS), k["slots"], st.offset
    )
    if key == more:
        st.offset = pager.next_offset(len(ITEMS), k["slots"], st.offset)
        ctx.render()
        return
    if key not in keys or first + keys.index(key) >= len(ITEMS):
        return
    item = ITEMS[first + keys.index(key)]
    if item == "extensions":
        st.ext_offset = 0
        ctx.goto(EXTENSIONS_PAGE)
    elif item == "problems" and ctx.has_page(SURVEILLANCE):
        ctx.state(SURVEILLANCE).offset = 0
        ctx.goto(SURVEILLANCE)


def _extensions(ctx):
    """The extensions the page lists: the poll's last read, None before
    the first read or when it failed."""
    data = ctx.state().data
    return None if data is None else data["extensions"]


def _render_extensions(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    st = ctx.state()
    extensions = _extensions(ctx)
    faces = {k["back"]: KeyFace(colors.BACK, ctx.t("BACK"))}
    if not extensions:
        if st.data is None:
            word = WAITING
        else:
            word = ctx.t("N/A") if extensions is None else ctx.t("NONE")
        faces[k["slots"][0]] = _face(
            colors.INFO_NA, ctx.t("SHELL EXT"), word
        )
    else:
        keys, more, first, index, pages = pager.paging(
            len(extensions), k["slots"], st.ext_offset
        )
        st.ext_offset = first
        if more is not None:
            faces[more] = KeyFace(
                colors.MORE, f"{ctx.t('MORE')}\n{index + 1}/{pages}"
            )
        for key, ext in zip(keys, extensions[first:]):
            faces[key] = extension_face(ctx, ext)
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _handle_extensions(ctx, key):
    k = ctx.keys
    if not k:
        ctx.home()
        return
    if key == k["back"]:
        ctx.goto(PAGE)
        return
    extensions = _extensions(ctx)
    if not extensions:
        return
    st = ctx.state()
    keys, more, first, _, _ = pager.paging(
        len(extensions), k["slots"], st.ext_offset
    )
    if key == more:
        st.ext_offset = pager.next_offset(
            len(extensions), k["slots"], st.ext_offset
        )
        ctx.render()
        return
    if key not in keys or first + keys.index(key) >= len(extensions):
        return
    st.ext_uuid = extensions[first + keys.index(key)]["uuid"]
    st.armed_until = None
    ctx.goto(EXTENSION_PAGE)


# ------------------------------------------------------- extension page


def _extension_keys(geo):
    if geo.total_keys < EXTENSION_MIN_KEYS:
        return None
    return {"back": 0, "face": 1, "toggle": 2, "prefs": 3}


def _shown_extension(ctx):
    """The entry of the page's extension in the last read, None before
    the first read, when the list is unreadable or no longer has it."""
    uuid = ctx.state().ext_uuid
    for ext in _extensions(ctx) or ():
        if ext["uuid"] == uuid:
            return ext
    return None


def _extension_gone(ctx):
    """A list was read and does not hold the page's extension."""
    return _extensions(ctx) is not None and _shown_extension(ctx) is None


def _armed(ctx):
    """DISABLE waits for its confirming second press."""
    until = ctx.state().armed_until
    return until is not None and time.monotonic() < until


def toggle_face(ctx, ext, armed=False):
    """ENABLE for an extension not enabled, DISABLE for an enabled one;
    DISABLE SURE?, red, while armed."""
    t = ctx.t
    if ext["enabled"] is not True:
        return _face(colors.INFO_EXT_ENABLE, t("ENABLE"))
    if armed:
        return _face(colors.CANCEL, t("DISABLE"), t("SURE?"))
    return _face(colors.INFO_EXT_DISABLE, t("DISABLE"))


def _prefs_open(ctx):
    """PREFS reads PREFS OPEN: GNOME refused a second preferences
    window less than PREFS_OPEN_SEC ago."""
    until = getattr(ctx.state(), "prefs_open_until", None)
    return until is not None and time.monotonic() < until


def prefs_face(ctx, already_open=False):
    """PREFS; PREFS OPEN, orange, while another preferences window holds
    GNOME's one place."""
    t = ctx.t
    if already_open:
        return _face(colors.INFO_EXT_PREFS_OPEN, t("PREFS"), t("OPEN"))
    return _face(colors.INFO_EXT_PREFS, t("PREFS"))


def _render_extension(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    ext = _shown_extension(ctx)
    faces = {k["back"]: KeyFace(colors.BACK, ctx.t("BACK"))}
    if ext is None:
        word = WAITING if ctx.state().data is None else ctx.t("N/A")
        faces[k["face"]] = _face(colors.INFO_NA, ctx.t("SHELL EXT"), word)
    else:
        faces[k["face"]] = extension_face(ctx, ext)
        faces[k["toggle"]] = toggle_face(ctx, ext, _armed(ctx))
        if ext.get("prefs"):
            faces[k["prefs"]] = prefs_face(ctx, _prefs_open(ctx))
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _act(verb, uuid, dbus, log):
    """The job of a toggle or PREFS press: (outcome of
    run_extension_command, the list read again after enable or disable,
    None after prefs). On PREFS_OPEN it focuses the window already open
    and writes one line saying so."""
    outcome = run_extension_command(verb, uuid, log)
    if outcome == PREFS_OPEN:
        shown = ("brought forward" if focus_prefs_window(dbus)
                 else "not brought forward: not listed, or no answer")
        log(
            f"gnome-extensions prefs {uuid}: a preferences window is "
            f"already open, GNOME shows one at a time; close it first "
            f"({shown})"
        )
    return outcome, read_extensions(log) if verb != "prefs" else None


def _acted(what):
    """then() of an _act job: keep the list read again, flash OK or
    ERR; after PREFS_OPEN no flash, the PREFS key reads PREFS OPEN."""

    def then(ctx, result, error):
        st = ctx.state()
        if error is not None:
            ctx.flash(False, f"{what} failed: {error!r}", grace=False)
        else:
            outcome, extensions = result
            if extensions is not None and st.data is not None:
                st.data = dict(st.data, extensions=extensions)
            if outcome == DONE:
                ctx.flash(True)
            elif outcome == PREFS_OPEN:
                st.prefs_open_until = time.monotonic() + PREFS_OPEN_SEC
            else:
                ctx.flash(False, f"{what} failed", grace=False)
        ctx.render()

    return then


def _handle_extension(ctx, key):
    k = ctx.keys
    if not k:
        ctx.home()
        return
    st = ctx.state()
    armed = _armed(ctx)
    st.armed_until = None
    if key == k["back"]:
        ctx.goto(EXTENSIONS_PAGE)
        return
    ext = _shown_extension(ctx)
    if ext is None:
        if armed:
            ctx.render()
        return
    if key == k["toggle"]:
        verb = "disable" if ext["enabled"] is True else "enable"
        if verb == "disable" and own_extension(ext["uuid"]) and not armed:
            st.armed_until = time.monotonic() + CONFIRM_SEC
            ctx.render()
            return
    elif key == k["prefs"] and ext.get("prefs"):
        verb = "prefs"
    else:
        if armed:
            ctx.render()
        return
    uuid, dbus, log = ext["uuid"], ctx.dbus, ctx.log
    if armed:
        ctx.render()
    ctx.run_blocking(lambda: _act(verb, uuid, dbus, log),
                     _acted(f"gnome-extensions {verb} {uuid}"))


def _tick_extension(ctx, now):
    """Leave for the list once the extension is gone; disarm DISABLE
    once CONFIRM_SEC ran out, and PREFS OPEN once PREFS_OPEN_SEC did."""
    if _extension_gone(ctx):
        ctx.goto(EXTENSIONS_PAGE)
        return
    st = ctx.state()
    if st.armed_until is not None and now >= st.armed_until:
        st.armed_until = None
        ctx.render()
    until = getattr(st, "prefs_open_until", None)
    if until is not None and now >= until:
        st.prefs_open_until = None
        ctx.render()


def _tick(ctx, now):
    if ctx.alerts()["revision"] != ctx.state().revision:
        ctx.render()


# ------------------------------------------------------------ home button


def _home_face(ctx):
    return KeyFace(colors.INFO_TITLE, ctx.t("INFO"), icon="info")


def _home_press(ctx):
    ctx.state().offset = 0
    ctx.goto(PAGE)


def _setup(ctx):
    st = ctx.state()
    st.data = None
    st.offset = 0
    st.ext_offset = 0
    st.ext_uuid = None
    st.armed_until = None
    st.prefs_open_until = None
    st.revision = None
    _RT.reset()
    _RT.started = short_commit(paths.DECK_DIR)


PLUGIN = Plugin(
    api=PLUGIN_API,
    pages=[
        Page(PAGE, _keys, _render, _handle, tick=_tick, period=TICK_SEC),
        Page(EXTENSIONS_PAGE, _keys, _render_extensions,
             _handle_extensions),
        Page(EXTENSION_PAGE, _extension_keys, _render_extension,
             _handle_extension, tick=_tick_extension, period=0.5),
    ],
    home_button=HomeButton(110, face=_home_face, press=_home_press),
    polls=[Poll(POLL_SEC, _shown, _read, _store)],
    setup=_setup,
)
