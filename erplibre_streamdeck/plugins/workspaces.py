# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Workspaces: the home button that names the active GNOME workspace,
and the page that renames it or switches to another one.

Everything comes from the ERPLibre Home extension (its contract 1.7):
GetWorkspaces gives the workspaces as its workspaces indicator shows
them, RenameWorkspace opens that indicator's rename dialog in the Shell
and ActivateWorkspace switches. A poll reads GetWorkspaces every
POLL_SEC, away from the lock, while the home screen shows the button or
the page shows, and only while the extension's interface is present.
`state().snap` is the last snapshot read (parse_snapshot), None until
one is; `state().status` says why there is none: "missing" (no answer,
the extension absent or its answer unreadable) or "old" (an extension
older than 1.7, which lacks the method). A failed read is written once
while it repeats (RepeatLog).

Home button: the active workspace's top-bar label, line prefix
included, on a dark shade of its colour under a band of the colour
itself (WS_THEME for the theme's colour); WKSP before the first read,
WKSP N/A without an answer, EXT OLD with an older extension. A press
opens the page on the screen of keys that holds the active workspace.
Its order, 95, comes after the buttons of the first rows of a small
deck: on a deck of three rows full of buttons it takes the place of
the last ones (RSRC, SURV, which has a fixture of its own).

Page "workspaces": BACK on key 0, RENAME on key 1 (the dialog for the
active workspace, RenameWorkspace(-1)), then one key per workspace in
index order: its label (GetWorkspaces' `label`, which carries that
workspace's own line prefix when the extension shows one, never the
bare `name`) on a dark shade of its colour, the active one
on a lighter shade framed in the colour itself. A press switches there
and reads the workspaces again in the same job. MORE (ui/pager.py)
pages through the workspaces the deck has no room for."""

import json
import sys

from erplibre_streamdeck import dbus as dbus_mod
from erplibre_streamdeck.plugin import (
    PLUGIN_API, HomeButton, KeyFace, Page, Plugin, Poll, RepeatLog,
)
from erplibre_streamdeck.ui import colors, pager, render
from erplibre_streamdeck.ui.text import wrap_button_label

PAGE = "workspaces"
POLL_SEC = 1.0
CALL_TIMEOUT_SEC = 2
# The share of the workspace colour kept in a key's background: dark
# enough for the white label to read on the palette's light colours.
SHADE = 0.4
ACTIVE_SHADE = 0.65
# The band of the home button and the frame of the active key, as a
# share of the key's side.
BAND = 0.14
FRAME = 0.06
# A label on a key: this many lines of this many characters.
LABEL_CHARS = 9
LABEL_LINES = 3


def _log(msg):
    """Context.log's line, for the poll's read, which has no Context."""
    print(f"[erplibre-home] workspaces: {msg}", file=sys.stderr, flush=True)


_POLL_LOG = RepeatLog(_log, "Workspaces")


# ------------------------------------------------------------------ model


def hex_color(value):
    """`#rrggbb` as an RGB tuple; None for anything else, the theme's
    colour ('') included."""
    if not isinstance(value, str) or len(value) != 7 or value[0] != "#":
        return None
    try:
        return tuple(int(value[i : i + 2], 16) for i in (1, 3, 5))
    except ValueError:
        return None


def shade(rgb, share):
    """`rgb` with each component scaled by `share`, rounded."""
    return tuple(round(c * share) for c in rgb)


def parse_snapshot(data):
    """The GetWorkspaces answer `data` (decoded JSON) as {"active",
    "workspaces": [{"index", "name", "label", "color"}]}, `color` an RGB
    tuple or None for the theme's; None when it is not an answer: not
    an object, no workspace, or a workspace without an integer index
    and a text name. A missing label reads as the name; the workspaces
    are kept in index order."""
    if not isinstance(data, dict):
        return None
    raw = data.get("workspaces")
    if not isinstance(raw, list) or not raw:
        return None
    out = []
    for ws in raw:
        if not isinstance(ws, dict):
            return None
        index, name = ws.get("index"), ws.get("name")
        if type(index) is not int or index < 0 or not isinstance(name, str):
            return None
        label = ws.get("label")
        out.append({
            "index": index,
            "name": name,
            "label": label if isinstance(label, str) and label else name,
            "color": hex_color(ws.get("color")),
        })
    out.sort(key=lambda ws: ws["index"])
    active = data.get("active")
    return {
        "active": active if type(active) is int else -1,
        "workspaces": out,
    }


def read_workspaces(dbus, log):
    """{"snap": parse_snapshot(...) or None, "status": "ok" | "old" |
    "missing"} of one GetWorkspaces call. An extension that lacks the
    method (Reply.lacks, in any locale of the Shell) is older: "old"."""
    r = dbus.call("GetWorkspaces", timeout=CALL_TIMEOUT_SEC)
    if not r.ok:
        log(f"GetWorkspaces dbus: {r.stderr}")
        return {
            "snap": None,
            "status": "old" if r.lacks("GetWorkspaces") else "missing",
        }
    try:
        snap = parse_snapshot(json.loads(r.string or ""))
    except ValueError:
        snap = None
    if snap is None:
        log(f"GetWorkspaces answer unreadable: {r.stdout}")
        return {"snap": None, "status": "missing"}
    return {"snap": snap, "status": "ok"}


def _active(snap):
    """The workspace of `snap` marked active, None when none is."""
    for ws in snap["workspaces"]:
        if ws["index"] == snap["active"]:
            return ws
    return None


# ------------------------------------------------------------------ polls


def _read():
    """The poll's read, without Context or lock."""
    with _POLL_LOG.watch() as log:
        return read_workspaces(dbus_mod, log)


def _store(ctx, result):
    """Keep a read_workspaces result; True when the deck shows another
    thing. A failed read drops the last snapshot: the button then says
    the workspaces are unknown rather than showing a stale name."""
    st = ctx.state()
    changed = st.snap != result["snap"] or st.status != result["status"]
    st.snap, st.status = result["snap"], result["status"]
    return changed


def _snap(ctx):
    """The last snapshot, None while the extension's interface is
    missing: the poll stops then and leaves the snapshot as it was, and
    the faces must not show it as the live workspaces. It shows again
    once the interface is back, until the next poll replaces it."""
    return ctx.state().snap if ctx.dbus_ok else None


def _shown(ctx):
    """The page shows, or the home screen shows the button; and the
    extension's interface is present."""
    if not ctx.dbus_ok:
        return False
    if ctx.page == PAGE:
        return True
    return ctx.page == "idle" and ctx.home_keys.get(ctx.plugin_id, -1) >= 0


# ------------------------------------------------------------------ faces


def _label(text):
    return wrap_button_label(text, LABEL_CHARS, LABEL_LINES)


def _band(color):
    """extra_draw of a band of `color` along the top edge."""

    def draw_band(draw, w, h):
        draw.rectangle((0, 0, w - 1, round(h * BAND)), fill=color)

    return draw_band


def _frame(color):
    """extra_draw of a frame of `color` around the key."""

    def draw_frame(draw, w, h):
        draw.rectangle(
            (0, 0, w - 1, h - 1), outline=color,
            width=max(2, round(min(w, h) * FRAME)),
        )

    return draw_frame


def _unavailable(ctx):
    """The face of the button without a snapshot."""
    st = ctx.state()
    if not ctx.dbus_ok or st.status == "missing":
        return KeyFace(colors.WS_NA, ctx.t("WKSP\nN/A"))
    if st.status == "old":
        return KeyFace(colors.WS_NA, ctx.t("EXT\nOLD"))
    return KeyFace(colors.WS_TITLE, ctx.t("WKSP"))


def _home_face(ctx):
    snap = _snap(ctx)
    ws = _active(snap) if snap else None
    if ws is None:
        return _unavailable(ctx)
    color = ws["color"] or colors.WS_THEME
    return KeyFace(
        shade(color, SHADE), _label(ws["label"]), extra_draw=_band(color)
    )


def workspace_face(ws, active):
    """The KeyFace of workspace `ws` on the page."""
    color = ws["color"] or colors.WS_THEME
    if active:
        return KeyFace(
            shade(color, ACTIVE_SHADE), _label(ws["label"]),
            extra_draw=_frame(color),
        )
    return KeyFace(shade(color, SHADE), _label(ws["label"]))


# ------------------------------------------------------------------- page


def _keys(geo):
    """BACK on key 0, RENAME on key 1, the workspaces after them; None
    under four keys."""
    if geo.total_keys < 4:
        return None
    return {"back": 0, "rename": 1, "slots": list(range(2, geo.total_keys))}


def _workspaces(ctx):
    snap = _snap(ctx)
    return snap["workspaces"] if snap else []


def _render(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    st = ctx.state()
    snap = _snap(ctx)
    items = _workspaces(ctx)
    faces = {
        k["back"]: KeyFace(colors.BACK, ctx.t("BACK")),
        k["rename"]: KeyFace(
            colors.WS_RENAME if snap else colors.WS_NA,
            ctx.t("RENAME"),
        ),
    }
    if not items:
        faces[k["slots"][0]] = _unavailable(ctx)
    keys, more, first, index, pages = pager.paging(
        len(items), k["slots"], st.offset
    )
    st.offset = first
    if more is not None:
        faces[more] = KeyFace(
            colors.MORE, f"{ctx.t('MORE')}\n{index + 1}/{pages}"
        )
    active = snap["active"] if snap else -1
    for key, ws in zip(keys, items[first:]):
        faces[key] = workspace_face(ws, ws["index"] == active)
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _rename(dbus, log):
    """RenameWorkspace(-1): the dialog for the active workspace."""
    r = dbus.call("RenameWorkspace", -1, timeout=CALL_TIMEOUT_SEC)
    if not r.true:
        log(f"RenameWorkspace dbus: {r.stdout} {r.stderr}")
    return r.true


def _activate(dbus, log, index):
    """ActivateWorkspace(index), then the workspaces read again, so the
    page shows the switch at once: (answer, read_workspaces result)."""
    r = dbus.call("ActivateWorkspace", index, timeout=CALL_TIMEOUT_SEC)
    if not r.true:
        log(f"ActivateWorkspace dbus: {r.stdout} {r.stderr}")
    return r.true, read_workspaces(dbus, log)


def _renamed(ctx, ok, error):
    if error is not None or not ok:
        ctx.flash(False, "RenameWorkspace failed"
                  + (f": {error!r}" if error is not None else ""))
    else:
        ctx.flash(True)
    ctx.render()


def _activated(index):
    def then(ctx, result, error):
        if error is not None:
            ctx.flash(False, f"ActivateWorkspace({index}) failed: {error!r}")
        else:
            ok, read = result
            _store(ctx, read)
            if not ok:
                ctx.flash(False, f"ActivateWorkspace({index}) failed")
        ctx.render()

    return then


def _handle(ctx, key):
    k = ctx.keys
    if not k or key == k["back"]:
        ctx.home()
        return
    st = ctx.state()
    dbus, log = ctx.dbus, ctx.log
    if key == k["rename"]:
        if _snap(ctx):
            ctx.run_blocking(lambda: _rename(dbus, log), _renamed)
        return
    items = _workspaces(ctx)
    keys, more, first, _, _ = pager.paging(len(items), k["slots"], st.offset)
    if more is not None and key == more:
        st.offset = pager.next_offset(len(items), k["slots"], st.offset)
        ctx.render()
        return
    if key not in keys:
        return
    at = first + keys.index(key)
    if at >= len(items):
        return
    index = items[at]["index"]
    ctx.run_blocking(lambda: _activate(dbus, log, index), _activated(index))


# ------------------------------------------------------------ home button


def _home_press(ctx):
    """Open the page on the screen that holds the active workspace."""
    st = ctx.state()
    snap = _snap(ctx)
    st.offset = 0
    if snap:
        for at, ws in enumerate(snap["workspaces"]):
            if ws["index"] == snap["active"]:
                st.offset = at
    ctx.goto(PAGE)


def _setup(ctx):
    st = ctx.state()
    st.snap = None
    st.status = None
    st.offset = 0


PLUGIN = Plugin(
    api=PLUGIN_API,
    setup=_setup,
    pages=[Page(PAGE, _keys, _render, _handle)],
    home_button=HomeButton(95, face=_home_face, press=_home_press),
    polls=[Poll(POLL_SEC, _shown, _read, _store)],
)
