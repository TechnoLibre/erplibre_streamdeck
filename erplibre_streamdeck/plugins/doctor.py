# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The doctor: a dashboard tile while a problem it can repair is open,
the page of the open problems, and their repairs.

The catalogue is ERPLibre's erplibre_home_doctor.py (doctor_client):
setup() locates it in paths.REPO_ROOT, and a poll starts, every
PROBE_SEC, a thread of this plugin that runs `--json` away from the
lock. The thread keeps the report in state().catalogue and hands each
probe result to the alert book (Context.report, source "probe"): a
problem found opens there, one probed fine is resolved there, and so
is one a probe opened that the report no longer finds (not probed now:
its plugin turned off, an earlier check failing). A problem of the
extension's D-Bus interface (DBUS_PROBE_IDS) opens only once two
probes DBUS_GRACE_SEC apart find it: the interface vanishes for a few
seconds while the extension hot reloads; the second probe is brought
forward to that delay. Without the doctor nothing is probed and the
tile never shows.

A problem is open when the alert book has it open, whoever reported it
(a probe, or a plugin such as timers); the doctor shows those the
catalogue describes. The tile shows while at least one of them has a
repair the deck runs (doctor_client.RUNNABLE_KINDS): red when one is
broken, orange otherwise.

Page "doctor": BACK, then one key per open problem, red (broken) or
orange (degraded), MORE when they do not fit. A problem whose repair
ran without closing it, when that repair needs a new session (the
extension installs and enables of GNOME Shell, or a problem the
catalogue repairs by `relogin`), shows RELOGIN in orange.

Page "doctor_confirm": CANCEL on key 0, the problem on key 1 (pressing
it opens its log in the extension, ShowProbeLog, with the exact
command of each repair), and one key per repair on the last keys: OK
and the repair's name for one the deck runs, the name alone for a
manual one (pressing it opens the same log). OK runs the repair as a
job:

- dbus_install_extension: GNOME Shell's InstallRemoteExtension, whose
  own dialog asks the user; no sudo;
- gnome_extension_enable: GNOME Shell's EnableExtension;
- extension_hot_exit, extension_reload: the extension's HotExit,
  HotReload;
- systemctl_user: `systemctl --user` with each argv of the repair, its
  verb among SYSTEMCTL_VERBS;
- terminal: the doctor's `--repair-command` first, which refuses any
  other kind, then a terminal (ptyxis, gnome-terminal, kgx, xterm)
  running the doctor's `--run-repair`, which shows the command and asks
  before running it; a sudo password is typed in that terminal only.
  Nothing runs through pkexec.

The job then runs `--json` again, SETTLE_SEC later, DBUS_GRACE_SEC
after a repair that reloads the extension; its result goes into the
alert book, so a repaired problem disappears. A terminal repair
finishes after the job: the probes then run every FAST_PROBE_SEC for
FAST_WINDOW_SEC."""

import re
import subprocess
import threading
import time

from erplibre_streamdeck import dbus as dbus_mod
from erplibre_streamdeck import doctor_client, paths, probe_log
from erplibre_streamdeck.plugin import (
    PLUGIN_API, KeyFace, Page, Plugin, Poll, TileProvider,
)
from erplibre_streamdeck.ui import colors, pager, problems, render

PAGE = "doctor"
CONFIRM = "doctor_confirm"
PROBE_SEC = 60.0
FAST_PROBE_SEC = 10.0
FAST_WINDOW_SEC = 300.0
# Before the probe that follows a repair: a reload or an enable takes
# effect in the Shell a moment after its call returns.
SETTLE_SEC = 2.0
# A probe that lands in a hot reload of the extension sees its D-Bus
# interface gone: these problems wait for a second probe this long
# after the first, and a reload repair waits this long before its
# probe.
DBUS_GRACE_SEC = dbus_mod.GRACE_SEC
DBUS_PROBE_IDS = ("extension_dbus_missing", "extension_contract_old")
RELOAD_KINDS = ("extension_reload", "extension_hot_exit")
# GNOME's consent dialog waits on the user.
INSTALL_TIMEOUT = 600
SYSTEMCTL_TIMEOUT = 30
SYSTEMCTL_VERBS = ("start", "restart", "reset-failed")
ARG_RE = re.compile(r"[A-Za-z0-9_.@-]{1,128}")
UUID_RE = re.compile(r"[A-Za-z0-9_.@-]{1,128}")
RELOGIN_KINDS = ("dbus_install_extension", "gnome_extension_enable")


# ---------------------------------------------------------------- probing


def _held_back(ctx, p, opened, now):
    """True while a D-Bus problem found by this probe waits for the
    confirming one (see the module docstring)."""
    st = ctx.state()
    if p["id"] not in DBUS_PROBE_IDS or p["id"] in opened:
        return False
    first = st.dbus_seen.setdefault(p["id"], now)
    if now - first >= DBUS_GRACE_SEC:
        return False
    st.next_probe = min(st.next_probe, first + DBUS_GRACE_SEC)
    return True


def publish(ctx, report):
    """Keep `report` as the catalogue, and hand its probe results to
    the alert book. Under the lock."""
    st = ctx.state()
    st.catalogue = {p["id"]: p for p in report["problems"]}
    st.order = [p["id"] for p in report["problems"]]
    opened = ctx.alerts()["open"]
    now = time.monotonic()
    failing = set()
    for p in report["problems"]:
        if p["probe_ok"] is not False:
            st.dbus_seen.pop(p["id"], None)
        if p["probe_ok"] is False:
            failing.add(p["id"])
            if _held_back(ctx, p, opened, now):
                continue
            st.dbus_seen.pop(p["id"], None)
            ctx.report(
                p["id"], p["severity"], p["detail"] or p["title"],
                p["detail"], group=p["group"], title=p["title"],
                source="probe",
            )
        elif p["probe_ok"] is True:
            ctx.report(p["id"], "ok", group=p["group"], source="probe")
    for pid, problem in opened.items():
        if problem["source"] == "probe" and pid not in failing:
            # Opened by a probe, no longer found by one.
            ctx.report(pid, "ok", source="probe")
    st.relogin &= set(ctx.alerts()["open"])


def _note_error(ctx, error):
    """Journal a failed --json once while it repeats."""
    st = ctx.state()
    if error != st.error and error:
        ctx.log(error)
    st.error = error


def probe_thread(ctx, doctor, token):
    """One --json run, away from the lock; its result is kept under
    the lock unless the plugin stopped or a newer run started."""
    report, error = doctor_client.read_report(doctor)
    with ctx.locked():
        st = ctx.state()
        if st.stopped or st.token != token:
            return
        st.in_flight = False
        _note_error(ctx, error)
        if report is not None:
            publish(ctx, report)
        if ctx.page in (PAGE, CONFIRM):
            ctx.render()


def _probe_due(ctx):
    st = ctx.state()
    return (
        st.doctor is not None
        and not st.in_flight
        and not st.stopped
        and time.monotonic() >= st.next_probe
    )


def _nothing():
    return None


def _start_probe(ctx, _data):
    """The poll's store: start the probe thread, and set when the next
    one is due."""
    st = ctx.state()
    now = time.monotonic()
    period = FAST_PROBE_SEC if now < st.fast_until else PROBE_SEC
    st.next_probe = now + period
    st.in_flight = True
    st.token += 1
    threading.Thread(
        target=probe_thread, args=(ctx, st.doctor, st.token), daemon=True
    ).start()
    return False


# ------------------------------------------------------------------ state


def runnable(problem):
    return any(
        r["kind"] in doctor_client.RUNNABLE_KINDS for r in problem["repairs"]
    )


def open_problems(ctx):
    """The open problems the catalogue describes, in its order."""
    st = ctx.state()
    opened = ctx.alerts()["open"]
    return [
        st.catalogue[pid]
        for pid in st.order
        if pid in opened and pid in st.catalogue
    ]


def _color(ctx, problem):
    if problem["id"] in ctx.state().relogin:
        return colors.SURV_DEGRADED
    return problems.state_color(problem["severity"])


def _label(ctx, problem):
    if problem["id"] in ctx.state().relogin:
        return ctx.t("RELOGIN")
    return ctx.t(problems.problem_label(problem["id"]))


# ------------------------------------------------------------------- tile


def _items(ctx):
    """One tile while an open problem has a repair the deck runs."""
    found = open_problems(ctx)
    if not any(runnable(p) for p in found):
        return []
    return [len(found)]


def _tile_face(ctx, count):
    found = open_problems(ctx)
    relogin = ctx.state().relogin
    severities = [
        "degraded" if p["id"] in relogin else p["severity"] for p in found
    ]
    color = problems.state_color(problems.worst(severities) or "degraded")
    return KeyFace(color, f"{ctx.t('DOCTOR')}\n{count}", icon="doctor")


def _tile_press(ctx, _item):
    ctx.state().offset = 0
    ctx.goto(PAGE)


# ------------------------------------------------------------ page doctor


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
    found = open_problems(ctx)
    keys, more, first, index, pages = pager.paging(
        len(found), k["slots"], st.offset
    )
    st.offset = first
    faces = {k["back"]: KeyFace(colors.BACK, ctx.t("BACK"))}
    if more is not None:
        faces[more] = KeyFace(
            colors.MORE, f"{ctx.t('MORE')}\n{index + 1}/{pages}"
        )
    for key, p in zip(keys, found[first:]):
        faces[key] = KeyFace(_color(ctx, p), _label(ctx, p))
    if not found:
        faces[k["slots"][0]] = KeyFace(colors.SURV_OK, ctx.t("ALL\nOK"))
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _handle(ctx, key):
    k = ctx.keys
    if not k or key == k["back"]:
        ctx.home()
        return
    st = ctx.state()
    found = open_problems(ctx)
    keys, more, first, _, _ = pager.paging(len(found), k["slots"], st.offset)
    if key == more:
        st.offset = pager.next_offset(len(found), k["slots"], st.offset)
        ctx.render()
        return
    if key not in keys or first + keys.index(key) >= len(found):
        return
    st.selected = found[first + keys.index(key)]["id"]
    ctx.goto(CONFIRM)


# ----------------------------------------------------------- page confirm


def _confirm_keys(geo):
    if geo.total_keys < 3:
        return None
    return {"cancel": 0, "cause": 1, "total": geo.total_keys}


def _repair_keys(k, repairs):
    """{key: repair}: the repairs on the last keys, in their order, as
    many as the keys after the cause key hold."""
    room = k["total"] - 2
    shown = repairs[:room]
    first = k["total"] - len(shown)
    return {first + i: r for i, r in enumerate(shown)}


def _selected(ctx):
    """The selected problem when it is still open, else None."""
    st = ctx.state()
    if st.selected in ctx.alerts()["open"]:
        return st.catalogue.get(st.selected)
    return None


def _render_confirm(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    problem = _selected(ctx)
    faces = {k["cancel"]: KeyFace(colors.CANCEL, ctx.t("CANCEL"))}
    if problem is None:
        faces[k["cause"]] = KeyFace(colors.SURV_OK, ctx.t("SOLVED"))
    else:
        faces[k["cause"]] = KeyFace(_color(ctx, problem), _label(ctx, problem))
        for key, r in _repair_keys(k, problem["repairs"]).items():
            label = ctx.t(problems.repair_label(r))
            if r["kind"] in doctor_client.RUNNABLE_KINDS:
                faces[key] = KeyFace(colors.CONFIRM, f"OK\n{label}")
            else:
                faces[key] = KeyFace(colors.REPAIR_MANUAL, label)
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def problem_log(ctx, problem):
    """The ShowProbeLog payload of one problem: its detail and the exact
    command of each repair."""
    lines = [problem["detail"] or problem["title"], ""]
    lines.append(ctx.t("Repairs:"))
    for r in problem["repairs"]:
        sudo = " (sudo)" if r["sudo"] else ""
        lines.append(f"- {r['label']}{sudo}")
        if r["command"]:
            lines.append(f"  {r['command']}")
    return {
        "title": problem["title"],
        "state": problem["severity"],
        "summary": problem["detail"] or problem["title"],
        "entries": [
            {
                "time": time.time(),
                "severity": problem["severity"],
                "message": problem["title"],
                "detail": "\n".join(lines),
            }
        ],
    }


def _handle_confirm(ctx, key):
    k = ctx.keys
    if not k or key == k["cancel"]:
        ctx.goto(PAGE)
        return
    problem = _selected(ctx)
    if problem is None:
        return
    if key == k["cause"]:
        probe_log.open_probe_log(
            ctx, problem["group"], problem_log(ctx, problem)
        )
        return
    repair = _repair_keys(k, problem["repairs"]).get(key)
    if repair is None:
        return
    if repair["kind"] not in doctor_client.RUNNABLE_KINDS:
        probe_log.open_probe_log(
            ctx, problem["group"], problem_log(ctx, problem)
        )
        return
    st = ctx.state()
    if repair["kind"] == "terminal" and st.doctor is None:
        ctx.flash(False, "no ERPLibre doctor: terminal repairs unavailable")
        ctx.render()
        return
    work = repair_work(repair, st.doctor, ctx.dbus, ctx.log)
    ctx.run_blocking(work, _repaired(problem, repair))


# ---------------------------------------------------------------- repairs


def _systemctl(argvs, log):
    """Run `systemctl --user` with each argv in order; True when every
    one exits 0. An argv whose verb or argument is not allowed stops
    before anything runs."""
    for argv in argvs:
        if (
            not argv
            or argv[0] not in SYSTEMCTL_VERBS
            or not all(ARG_RE.fullmatch(a) for a in argv)
        ):
            log(f"systemctl argv refused: {argv!r}")
            return False
    for argv in argvs:
        try:
            done = subprocess.run(
                ["systemctl", "--user"] + list(argv),
                capture_output=True, text=True, timeout=SYSTEMCTL_TIMEOUT,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            log(f"systemctl --user {' '.join(argv)}: {exc}")
            return False
        if done.returncode != 0:
            log(
                f"systemctl --user {' '.join(argv)}: exit "
                f"{done.returncode} {(done.stderr or '').strip()}"
            )
            return False
    return True


def run_repair(repair, doctor, dbus, log):
    """(ok, message) of one repair. Runs as a job, outside the lock."""
    kind = repair["kind"]
    if kind in ("dbus_install_extension", "gnome_extension_enable"):
        uuid = repair.get("uuid", "")
        if not UUID_RE.fullmatch(uuid):
            return False, f"bad extension uuid {uuid!r}"
        if kind == "dbus_install_extension":
            r = dbus.shell_call(
                "InstallRemoteExtension", uuid, timeout=INSTALL_TIMEOUT
            )
            return r.string == "successful", r.string or r.stderr
        r = dbus.shell_call("EnableExtension", uuid, timeout=10)
        return r.true, r.stdout or r.stderr
    if kind == "extension_hot_exit":
        r = dbus.call("HotExit", timeout=10)
        return r.true, r.stdout or r.stderr
    if kind == "extension_reload":
        # HotReload answers the new uuid, '' when it failed.
        r = dbus.call("HotReload", timeout=10)
        return bool(r.string), r.string or r.stderr or "HotReload failed"
    if kind == "systemctl_user":
        ok = _systemctl(repair.get("argv") or [], log)
        return ok, "" if ok else "systemctl --user failed"
    if kind == "terminal":
        command, error = doctor_client.repair_command(doctor, repair["id"])
        if command is None:
            return False, error
        log(f"terminal repair {repair['id']}: {command}")
        opened = doctor_client.open_terminal(
            doctor_client.terminal_candidates(
                doctor.root, doctor.argv("--run-repair", repair["id"])
            ),
            doctor.root,
        )
        if opened is None:
            return False, "no terminal found"
        return True, opened
    return False, f"{kind} is not run by the deck"


def repair_work(repair, doctor, dbus, log):
    """work() of a repair job: the repair, then the doctor's --json
    again (after SETTLE_SEC, DBUS_GRACE_SEC for a reload, nothing for a
    terminal repair). Only its arguments."""

    def work():
        ok, message = run_repair(repair, doctor, dbus, log)
        report = error = None
        if doctor is not None:
            if repair["kind"] in RELOAD_KINDS:
                time.sleep(DBUS_GRACE_SEC)
            elif repair["kind"] != "terminal":
                time.sleep(SETTLE_SEC)
            report, error = doctor_client.read_report(doctor)
        return {"ok": ok, "message": message, "report": report,
                "error": error}

    return work


def needs_relogin(problem, repair):
    return repair["kind"] in RELOGIN_KINDS or any(
        r["id"] == "relogin" for r in problem["repairs"]
    )


def _repaired(problem, repair):
    """then() of a repair job: the new report goes into the alert book;
    OK when the problem closed, or when a terminal opened (the probes
    then run often); RELOGIN when it stayed open after a repair that
    needs a new session; ERR otherwise. Back to the doctor page, or
    home once nothing is open."""
    pid, rid = problem["id"], repair["id"]

    # A failure of GNOME Shell's own extension service is no blip of
    # the ERPLibre Home extension: it skips the kernel's grace delay.
    grace = repair["kind"] not in RELOGIN_KINDS

    def then(ctx, result, error):
        st = ctx.state()
        if error is not None:
            ctx.flash(False, f"repair {rid} failed: {error!r}", grace=grace)
            ctx.render()
            return
        _note_error(ctx, result["error"])
        if result["report"] is not None:
            publish(ctx, result["report"])
        still_open = pid in ctx.alerts()["open"]
        if not result["ok"]:
            ctx.flash(
                False, f"repair {rid} failed: {result['message']}",
                grace=grace,
            )
        elif repair["kind"] == "terminal":
            now = time.monotonic()
            st.fast_until = now + FAST_WINDOW_SEC
            st.next_probe = min(st.next_probe, now + FAST_PROBE_SEC)
            ctx.flash(True)
        elif not still_open:
            ctx.flash(True)
        elif needs_relogin(problem, repair):
            st.relogin.add(pid)
            ctx.flash(True)
        else:
            ctx.flash(False, f"repair {rid} left {pid} open")
        if open_problems(ctx):
            ctx.goto(PAGE)
        else:
            ctx.home()

    return then


# -------------------------------------------------------- setup, shutdown


def _setup(ctx):
    st = ctx.state()
    st.doctor = doctor_client.locate(paths.REPO_ROOT)
    st.catalogue = {}
    st.order = []
    st.relogin = set()
    # D-Bus problem id -> monotonic time a probe first found it, while
    # it waits for the confirming probe.
    st.dbus_seen = {}
    st.error = None
    st.selected = None
    st.offset = 0
    st.in_flight = False
    st.stopped = False
    st.token = 0
    st.next_probe = float("-inf")
    st.fast_until = float("-inf")
    if st.doctor is None:
        ctx.log("no ERPLibre doctor: nothing is probed")


def _shutdown(ctx):
    """The probe thread keeps nothing once this has run; it is not
    waited for."""
    ctx.state().stopped = True


PLUGIN = Plugin(
    api=PLUGIN_API,
    pages=[
        Page(PAGE, _keys, _render, _handle),
        Page(CONFIRM, _confirm_keys, _render_confirm, _handle_confirm),
    ],
    tiles=[TileProvider(5, items=_items, face=_tile_face, press=_tile_press)],
    polls=[Poll(1.0, _probe_due, _nothing, _start_probe)],
    setup=_setup,
    shutdown=_shutdown,
)
