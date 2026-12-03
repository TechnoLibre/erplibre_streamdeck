# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Surveillance: the SURV home button, the page of the probes, the page
of one probe group, where a problem opens its repair, and the page of
the alert history.

Everything comes from the kernel's alert book (Context.alerts): the
problems open now, from the doctor's probes and from the plugins'
reports, ERR flashes and exceptions, and the history of the alerts.
This plugin probes nothing itself.

Home button SURV: dim blue while nothing is open, red while a broken
problem is, orange while only degraded ones are. It comes after the
other buttons (order 105); when the home page shown has no SURV
button (a deck whose home buttons page behind MORE, a keymap.json
layout that does not name it), a fixture puts the same key on the last
key of the deck, so every home page shows the alert colour. That
fixture comes before the others (order 5), so none takes the last key
first; a keymap.json layout that names the last key still keeps it.

Page "surveillance": BACK on key 0, HIST on the last key, and between
them one key per probe group: the catalogue's groups (problems.GROUPS),
then, sorted, every other group the book names, among them the
`plugin.<id>` group of a plugin that failed. A group is red when an
open problem of it is broken, orange when one is degraded, with the
number open on a second line; dim green when it was probed and nothing
is open, or for a plugin with no open failure; dim grey when never
probed. MORE pages through the groups a deck has no room for. A group
key opens page "surveillance_group".

Page "surveillance_group": BACK on key 0 (to the probes), SHOW on key
1, which opens, in the extension, the log of the group (ShowProbeLog):
its state, its open problems with the repairs the doctor names, and
its history entries. Then one key per open problem of the group,
oldest first, in its severity's colour (RELOGIN in orange when its
repair needs a new session); MORE pages through them. With none open,
the first of those keys reads ALL OK, or NOT PROBED for a group never
probed. A problem the doctor's catalogue describes opens its
confirmation, page "doctor_confirm", which nothing runs before OK;
any other problem, and every problem without the doctor, opens the
group's log. A press acts on the problem the key showed
(`state().shown`), not on one a redraw would put there since; ERR when
it is no longer open.

HIST opens page "surveillance_history" and, in the extension, the
whole history (ShowAlertHistory). The page shows the newest alerts, one
per key: their age and their group, coloured by their severity
(a resolution in dim green); MORE pages; a key opens its group's log.

The pages redraw when the book changes (its revision), checked every
TICK_SEC; the history page also every AGE_REFRESH_SEC, so its ages
move on."""

import time

from erplibre_streamdeck import probe_log
from erplibre_streamdeck.plugin import (
    PLUGIN_API, Fixture, HomeButton, KeyFace, Page, Plugin,
)
from erplibre_streamdeck.ui import colors, pager, problems, render

PAGE = "surveillance"
GROUP = "surveillance_group"
HISTORY = "surveillance_history"
TICK_SEC = 2.0
AGE_REFRESH_SEC = 60.0
DOCTOR = "doctor"
DOCTOR_CONFIRM = "doctor_confirm"


# ------------------------------------------------------------------ model


def groups(snapshot):
    """The probe groups a page shows: the catalogue's, then every other
    group of the open problems and of the history, sorted."""
    seen = {p["group"] for p in snapshot["open"].values()}
    seen |= {e["probe_id"] for e in snapshot["history"]}
    seen |= set(snapshot["probed"])
    return list(problems.GROUPS) + sorted(seen - set(problems.GROUPS))


def group_open(snapshot, group):
    """The open problems of `group`, oldest first."""
    return sorted(
        (p for p in snapshot["open"].values() if p["group"] == group),
        key=lambda p: (p["since"], p["id"]),
    )


def group_state(snapshot, group):
    """"broken", "degraded", "ok" or "unknown" (never probed)."""
    worst = problems.worst(p["severity"] for p in group_open(snapshot, group))
    if worst:
        return worst
    if group in snapshot["probed"] or group.startswith("plugin."):
        return "ok"
    if any(e["probe_id"] == group for e in snapshot["history"]):
        return "ok"
    return "unknown"


def overall(snapshot):
    """The worst severity open, or None."""
    return problems.worst(p["severity"] for p in snapshot["open"].values())


def age(seconds):
    """A short age: "now", "5m", "3h", "2d"."""
    seconds = max(0, int(seconds))
    if seconds < 60:
        return "now"
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 86400:
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"


def _catalogue(ctx):
    """The doctor's last report by problem id, {} without it."""
    return dict(getattr(ctx.state(DOCTOR), "catalogue", None) or {})


def _relogin(ctx):
    """The problem ids whose repair needs a new session, empty without
    the doctor."""
    return set(getattr(ctx.state(DOCTOR), "relogin", None) or ())


def _title(ctx, group):
    return f"{ctx.t('Surveillance')}: {group}"


def group_payload(ctx, snapshot, group):
    """The ShowProbeLog payload of `group`."""
    catalogue = _catalogue(ctx)
    found = group_open(snapshot, group)
    entries = []
    for p in found:
        lines = [p["detail"] or p["message"]]
        repairs = catalogue.get(p["id"], {}).get("repairs", [])
        if repairs:
            lines += ["", ctx.t("Repairs:")]
            for r in repairs:
                lines.append(f"- {r['label']}")
                if r["command"]:
                    lines.append(f"  {r['command']}")
        entries.append(
            {
                "time": p["last"],
                "severity": p["severity"],
                "message": p["title"] or p["message"] or p["id"],
                "detail": "\n".join(lines),
            }
        )
    entries += [
        probe_log.entry(e)
        for e in snapshot["history"]
        if e["probe_id"] == group
    ]
    state = group_state(snapshot, group)
    if found:
        summary = f"{ctx.t('Open problems:')} " + "; ".join(
            p["title"] or p["id"] for p in found
        )
    elif state == "unknown":
        summary = ctx.t("Not probed yet.")
    else:
        summary = ctx.t("No open problem.")
    return {
        "title": _title(ctx, group),
        "state": state,
        "summary": summary[:512],
        "entries": entries,
    }


def history_payload(ctx, snapshot):
    """The ShowAlertHistory payload."""
    return {
        "title": ctx.t("Alert history"),
        "entries": [
            probe_log.entry(e, True, _title(ctx, e["probe_id"]))
            for e in snapshot["history"]
        ],
    }


# ------------------------------------------------------------ home button


def _home_face(ctx):
    worst = overall(ctx.alerts())
    color = problems.state_color(worst) if worst else colors.SURV_TITLE
    return KeyFace(color, ctx.t("SURV"), icon="surveillance")


def _home_press(ctx):
    ctx.state().offset = 0
    ctx.goto(PAGE)


def _fixture_place(geo, home_keys):
    """The last key, when the home page shown has no SURV button: a
    keymap.json layout that does not name it, or another home page,
    still shows the alert colour. Placed before the other fixtures
    (order 5), so the key is theirs only when this page shows SURV."""
    if home_keys.get("surveillance", -1) >= 0:
        return []
    return [geo.total_keys - 1]


# -------------------------------------------------------------- page tick


def _tick(ctx, now):
    revision = ctx.alerts()["revision"]
    st = ctx.state()
    if revision != st.revision or (
        ctx.page == HISTORY and now - st.aged_at >= AGE_REFRESH_SEC
    ):
        st.revision = revision
        ctx.render()


# --------------------------------------------------------- page of probes


def _keys(geo):
    if geo.total_keys < 3:
        return None
    last = geo.total_keys - 1
    return {"back": 0, "hist": last, "slots": list(range(1, last))}


def _group_face(ctx, snapshot, group):
    state = group_state(snapshot, group)
    count = len(group_open(snapshot, group))
    label = ctx.t(problems.group_label(group))
    if count:
        label = f"{label}\n{count}"
    return KeyFace(problems.state_color(state), label)


def _render(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    st = ctx.state()
    snapshot = ctx.alerts()
    st.revision = snapshot["revision"]
    names = groups(snapshot)
    keys, more, first, index, pages = pager.paging(
        len(names), k["slots"], st.offset
    )
    st.offset = first
    faces = {
        k["back"]: KeyFace(colors.BACK, ctx.t("BACK")),
        k["hist"]: KeyFace(colors.SURV_HISTORY, ctx.t("HIST")),
    }
    if more is not None:
        faces[more] = KeyFace(
            colors.MORE, f"{ctx.t('MORE')}\n{index + 1}/{pages}"
        )
    for key, group in zip(keys, names[first:]):
        faces[key] = _group_face(ctx, snapshot, group)
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _handle(ctx, key):
    k = ctx.keys
    if not k or key == k["back"]:
        ctx.home()
        return
    st = ctx.state()
    snapshot = ctx.alerts()
    if key == k["hist"]:
        st.hist_offset = 0
        probe_log.open_alert_history(ctx, history_payload(ctx, snapshot))
        ctx.goto(HISTORY)
        return
    names = groups(snapshot)
    keys, more, first, _, _ = pager.paging(len(names), k["slots"], st.offset)
    if key == more:
        st.offset = pager.next_offset(len(names), k["slots"], st.offset)
        ctx.render()
        return
    if key not in keys or first + keys.index(key) >= len(names):
        return
    st.group = names[first + keys.index(key)]
    st.group_offset = 0
    ctx.goto(GROUP)


# ----------------------------------------------------------- group page


def _group_keys(geo):
    if geo.total_keys < 3:
        return None
    return {"back": 0, "show": 1, "slots": list(range(2, geo.total_keys))}


def _problem_face(ctx, problem, relogin):
    if problem["id"] in relogin:
        return KeyFace(colors.SURV_DEGRADED, ctx.t("RELOGIN"))
    return KeyFace(
        problems.state_color(problem["severity"]),
        ctx.t(problems.problem_label(problem["id"])),
    )


def _render_group(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    st = ctx.state()
    snapshot = ctx.alerts()
    st.revision = snapshot["revision"]
    found = group_open(snapshot, st.group)
    keys, more, first, index, pages = pager.paging(
        len(found), k["slots"], st.group_offset
    )
    st.group_offset = first
    label = ctx.t(problems.group_label(st.group))
    faces = {
        k["back"]: KeyFace(colors.BACK, ctx.t("BACK")),
        k["show"]: KeyFace(colors.SURV_SHOW, f"{ctx.t('SHOW')}\n{label}"),
    }
    if more is not None:
        faces[more] = KeyFace(
            colors.MORE, f"{ctx.t('MORE')}\n{index + 1}/{pages}"
        )
    relogin = _relogin(ctx)
    st.shown = {}
    for key, p in zip(keys, found[first:]):
        faces[key] = _problem_face(ctx, p, relogin)
        st.shown[key] = p["id"]
    if not found:
        state = group_state(snapshot, st.group)
        text = "NOT\nPROBED" if state == "unknown" else "ALL\nOK"
        faces[k["slots"][0]] = KeyFace(
            problems.state_color(state), ctx.t(text)
        )
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _handle_group(ctx, key):
    k = ctx.keys
    if not k or key == k["back"]:
        ctx.goto(PAGE)
        return
    st = ctx.state()
    snapshot = ctx.alerts()
    group = st.group
    if key == k["show"]:
        probe_log.open_probe_log(
            ctx, group, group_payload(ctx, snapshot, group)
        )
        return
    pid = st.shown.get(key)
    if pid is None:
        found = group_open(snapshot, group)
        _, more, _, _, _ = pager.paging(
            len(found), k["slots"], st.group_offset
        )
        if key == more:
            st.group_offset = pager.next_offset(
                len(found), k["slots"], st.group_offset
            )
            ctx.render()
        return
    if pid not in snapshot["open"]:
        ctx.log(f"problem {pid} closed since the key showed it")
        ctx.flash(False)
        ctx.render()
        return
    if ctx.has_page(DOCTOR_CONFIRM) and pid in _catalogue(ctx):
        ctx.state(DOCTOR).selected = pid
        ctx.goto(DOCTOR_CONFIRM)
        return
    probe_log.open_probe_log(ctx, group, group_payload(ctx, snapshot, group))


# -------------------------------------------------------- history page


def _history_keys(geo):
    if geo.total_keys < 3:
        return None
    return {"back": 0, "slots": list(range(1, geo.total_keys))}


def _render_history(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    st = ctx.state()
    snapshot = ctx.alerts()
    st.revision = snapshot["revision"]
    st.aged_at = time.monotonic()
    entries = snapshot["history"]
    keys, more, first, index, pages = pager.paging(
        len(entries), k["slots"], st.hist_offset
    )
    st.hist_offset = first
    faces = {k["back"]: KeyFace(colors.BACK, ctx.t("BACK"))}
    if more is not None:
        faces[more] = KeyFace(
            colors.MORE, f"{ctx.t('MORE')}\n{index + 1}/{pages}"
        )
    now = time.time()
    for key, e in zip(keys, entries[first:]):
        label = ctx.t(problems.group_label(e["probe_id"]))
        faces[key] = KeyFace(
            problems.state_color(e["severity"]),
            f"{ctx.t(age(now - e['time']))}\n{label}",
        )
    if not entries:
        faces[k["slots"][0]] = KeyFace(
            colors.SURV_OK, ctx.t("NO\nALERTS")
        )
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _handle_history(ctx, key):
    k = ctx.keys
    if not k or key == k["back"]:
        ctx.goto(PAGE)
        return
    st = ctx.state()
    snapshot = ctx.alerts()
    entries = snapshot["history"]
    keys, more, first, _, _ = pager.paging(
        len(entries), k["slots"], st.hist_offset
    )
    if key == more:
        st.hist_offset = pager.next_offset(
            len(entries), k["slots"], st.hist_offset
        )
        ctx.render()
        return
    if key not in keys or first + keys.index(key) >= len(entries):
        return
    group = entries[first + keys.index(key)]["probe_id"]
    probe_log.open_probe_log(ctx, group, group_payload(ctx, snapshot, group))


# ------------------------------------------------------------------ setup


def _setup(ctx):
    st = ctx.state()
    st.offset = 0
    st.group = problems.GROUPS[0]
    st.group_offset = 0
    st.shown = {}
    st.hist_offset = 0
    st.revision = None
    st.aged_at = float("-inf")


PLUGIN = Plugin(
    api=PLUGIN_API,
    pages=[
        Page(PAGE, _keys, _render, _handle, tick=_tick, period=TICK_SEC),
        Page(GROUP, _group_keys, _render_group, _handle_group,
             tick=_tick, period=TICK_SEC),
        Page(HISTORY, _history_keys, _render_history, _handle_history,
             tick=_tick, period=TICK_SEC),
    ],
    home_button=HomeButton(105, face=_home_face, press=_home_press),
    fixtures=[
        Fixture(
            5,
            _fixture_place,
            lambda ctx, key, index: _home_face(ctx),
            lambda ctx, key, index: _home_press(ctx),
        )
    ],
    setup=_setup,
)
