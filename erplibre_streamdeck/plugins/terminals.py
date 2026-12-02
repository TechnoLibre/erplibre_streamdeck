# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Terminals: one key per terminal window; a tap focuses it, a long
press opens its menu, which renames it or gives it a colour.

Everything comes from the ERPLibre Home extension (its contract 1.9):
ListTerminals gives the terminal windows with the name and the colour
the user gave them, the names and colours the extension's terminals
indicator shows too, and the workspace of each; GetWorkspaces, read
right after it (the extension's contract 1.7), gives the colour of each
workspace and, from its contract 1.12, its place in the layout;
FocusWindowById focuses one, RenameTerminal opens the extension's
rename dialog in the Shell and SetTerminalColor colours one. A failed
GetWorkspaces leaves the terminals without their workspace's colour and
place, and the read stays good. A poll reads both every POLL_SEC,
away from the lock, while the home screen shows the button or one of
the two pages shows, and only while the extension's interface is
present. `state().snap` is
the last snapshot read (parse_snapshot), None until one is;
`state().status` says why there is none: "missing" (no answer, the
extension absent or its answer unreadable) or "old" (an extension older
than 1.9, which lacks the method). A failed read is written once while
it repeats (RepeatLog).

Home button: TERM and the number of terminal windows, on the terminal
icon; TERM N/A without an answer, EXT OLD with an older extension. A
press opens the page on its first screen.

Page "terminals": BACK on key 0, then one key per terminal in the
extension's order (by workspace, then window id): its workspace's
place ("R2C3", "C3" or "R3", GetWorkspaces' `place`) on the first line
and its label wrapped on the others, or the label alone on LABEL_LINES
lines without a place; on a dark shade of its workspace's colour
(WS_THEME for a workspace without one; the terminal's own colour, else
TERM_PLAIN, for a window on every workspace or when GetWorkspaces does
not answer) under a band of the terminal's own colour, or of the
background's without one; the focused one on a lighter shade, framed
in the band's colour. MORE (ui/pager.py) pages through the terminals
the deck has no room for. A tap, at the release, focuses the terminal
and reads the terminals again in the same job. A press held
kernel.HOLD_SEC on a terminal, its ring filling meanwhile, opens that
terminal's menu. Both act on the terminal the key showed at the press
(`state().pressed`), not on one a poll has put there since; ERR when it
is gone.

Page "terminal_menu": BACK on key 0 (to the list), the terminal's face
on key 1 when the deck has MENU_PREVIEW_KEYS keys or more (a press
focuses it), RENAME (the extension's dialog), NO COLOR, then one key
per colour of the extension's palette, the current colour framed (dark
on a light colour, colors.mark_on), MORE paging them. A colour is set,
and the terminals read again, in one job; the menu stays. Once the
terminal's window is gone, the menu leaves for the list. Under
MENU_MIN_KEYS keys the page says the deck is too small."""

import json
import sys

from erplibre_streamdeck import dbus as dbus_mod
from erplibre_streamdeck.plugin import (
    PLUGIN_API, HomeButton, KeyFace, Page, Plugin, Poll, RepeatLog,
)
from erplibre_streamdeck.plugins import workspaces
from erplibre_streamdeck.ui import colors, pager, render
from erplibre_streamdeck.ui.colors import hex_color, shade
from erplibre_streamdeck.ui.text import wrap_button_label

PAGE = "terminals"
MENU = "terminal_menu"
POLL_SEC = 1.0
CALL_TIMEOUT_SEC = 2
# The share of the terminal colour kept in a key's background: dark
# enough for the white label to read on the palette's light colours.
SHADE = 0.4
FOCUSED_SHADE = 0.65
# The band of a terminal key and the frame of the focused one or of the
# current colour, as a share of the key's side.
BAND = 0.14
FRAME = 0.06
# A label on a key: this many lines of this many characters.
LABEL_CHARS = 9
LABEL_LINES = 3
# The menu needs BACK, RENAME, NO COLOR and two keys for the palette
# (a colour and MORE); its preview key shows from this many keys.
MENU_MIN_KEYS = 5
MENU_PREVIEW_KEYS = 8


def _log(msg):
    """Context.log's line, for the poll's read, which has no Context."""
    print(f"[erplibre-home] terminals: {msg}", file=sys.stderr, flush=True)


_POLL_LOG = RepeatLog(_log, "Terminals")


# ------------------------------------------------------------------ model


def parse_snapshot(data):
    """The ListTerminals answer `data` (decoded JSON) as {"palette":
    [{"name", "hex", "rgb"}], "terminals": [{"id", "label", "hex",
    "color", "workspace", "focused"}]}, `color` an RGB tuple or None for
    a terminal without one, `workspace` an index or None for a window on
    every workspace, in the extension's order; None when it is not an
    answer: not an object, no terminal list, or a terminal without a
    text id of digits. A missing label reads as the id; a palette
    entry that is not a `#rrggbb` is dropped."""
    if not isinstance(data, dict):
        return None
    raw = data.get("terminals")
    if not isinstance(raw, list):
        return None
    terminals = []
    for t in raw:
        if not isinstance(t, dict):
            return None
        tid = t.get("id")
        if not isinstance(tid, str) or not tid.isdigit():
            return None
        label = t.get("label")
        color = hex_color(t.get("color"))
        terminals.append({
            "id": tid,
            "label": label if isinstance(label, str) and label else tid,
            "hex": t.get("color") if color else "",
            "color": color,
            "workspace": _index(t.get("workspace")),
            "focused": t.get("focused") is True,
        })
    palette = []
    for p in data.get("palette") or []:
        if not isinstance(p, dict):
            continue
        rgb = hex_color(p.get("color"))
        if rgb is None:
            continue
        name = p.get("name")
        palette.append({
            "name": name if isinstance(name, str) else "",
            "hex": p["color"],
            "rgb": rgb,
        })
    return {"palette": palette, "terminals": terminals}


def _index(value):
    """`value` when it is a workspace index (an int, not a bool, from
    0), else None."""
    return value if type(value) is int and value >= 0 else None


def workspace_marks(dbus, log):
    """{workspace index: (RGB, place)} of one GetWorkspaces call, a
    workspace without a colour taking WS_THEME as the Workspaces page
    shows it, `place` "" from an extension older than its contract
    1.12; {} when the call fails or its answer is unreadable."""
    read = workspaces.read_workspaces(dbus, log)
    if read["snap"] is None:
        return {}
    return {ws["index"]: (ws["color"] or colors.WS_THEME, ws["place"])
            for ws in read["snap"]["workspaces"]}


def with_workspaces(snap, marks):
    """`snap` with "ws_color" and "ws_place" on each terminal: the
    colour and place of its workspace in `marks` (workspace_marks),
    None and "" when it has none there."""
    terminals = []
    for t in snap["terminals"]:
        color, place = marks.get(t["workspace"], (None, ""))
        terminals.append(dict(t, ws_color=color, ws_place=place))
    return dict(snap, terminals=terminals)


def read_terminals(dbus, log):
    """{"snap": parse_snapshot(...) or None, "status": "ok" | "old" |
    "missing"} of one ListTerminals call, then, once it answered with a
    terminal on one workspace, of GetWorkspaces for the colour and place
    of each terminal's workspace (with_workspaces), whose failure
    changes neither the snapshot's terminals nor the status. An
    extension that lacks ListTerminals (Reply.lacks, in any locale of
    the Shell) is older: "old"."""
    r = dbus.call("ListTerminals", timeout=CALL_TIMEOUT_SEC)
    if not r.ok:
        log(f"ListTerminals dbus: {r.stderr}")
        return {
            "snap": None,
            "status": "old" if r.lacks("ListTerminals") else "missing",
        }
    try:
        snap = parse_snapshot(json.loads(r.string or ""))
    except ValueError:
        snap = None
    if snap is None:
        log(f"ListTerminals answer unreadable: {r.stdout}")
        return {"snap": None, "status": "missing"}
    if any(t["workspace"] is not None for t in snap["terminals"]):
        snap = with_workspaces(snap, workspace_marks(dbus, log))
    else:
        snap = with_workspaces(snap, {})
    return {"snap": snap, "status": "ok"}


# ------------------------------------------------------------------ polls


def _read():
    """The poll's read, without Context or lock."""
    with _POLL_LOG.watch() as log:
        return read_terminals(dbus_mod, log)


def _store(ctx, result):
    """Keep a read_terminals result; True when the deck shows another
    thing. A failed read drops the last snapshot: the keys then say the
    terminals are unknown rather than showing stale ones."""
    st = ctx.state()
    changed = st.snap != result["snap"] or st.status != result["status"]
    st.snap, st.status = result["snap"], result["status"]
    return changed


def _snap(ctx):
    """The last snapshot, None while the extension's interface is
    missing: the poll stops then and leaves the snapshot as it was."""
    return ctx.state().snap if ctx.dbus_ok else None


def _shown(ctx):
    """One of the pages shows, or the home screen shows the button; and
    the extension's interface is present."""
    if not ctx.dbus_ok:
        return False
    if ctx.page in (PAGE, MENU):
        return True
    return ctx.page == "idle" and ctx.home_keys.get(ctx.plugin_id, -1) >= 0


def _terminals(ctx):
    snap = _snap(ctx)
    return snap["terminals"] if snap else []


def _find(ctx, tid):
    """The terminal of id `tid` in the last snapshot, None when gone."""
    for t in _terminals(ctx):
        if t["id"] == tid:
            return t
    return None


# ------------------------------------------------------------------ faces


def _label(text, place=""):
    """`text` wrapped on LABEL_LINES lines; under `place`, a line of its
    own, when there is one."""
    if not place:
        return wrap_button_label(text, LABEL_CHARS, LABEL_LINES)
    return "\n".join((
        wrap_button_label(place, LABEL_CHARS, 1),
        wrap_button_label(text, LABEL_CHARS, LABEL_LINES - 1),
    ))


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


def terminal_face(t):
    """The KeyFace of terminal `t`: its workspace's place ("ws_place")
    over its label, on a shade of its workspace's colour ("ws_color";
    its own colour, else TERM_PLAIN, without one), under a band of its
    own colour, else of the background's; lighter and framed in the
    band's colour when it has the focus. A `t` straight from
    parse_snapshot, without both fields, has neither."""
    base = t.get("ws_color") or t["color"] or colors.TERM_PLAIN
    mark = t["color"] or base
    text = _label(t["label"], t.get("ws_place", ""))
    if t["focused"]:
        return KeyFace(shade(base, FOCUSED_SHADE), text,
                       extra_draw=_frame(mark))
    return KeyFace(shade(base, SHADE), text, extra_draw=_band(mark))


def _unavailable(ctx):
    """The face of the button, or of the first key of the list, without
    a snapshot."""
    st = ctx.state()
    if not ctx.dbus_ok or st.status == "missing":
        return KeyFace(colors.TERM_NA, ctx.t("TERM\nN/A"))
    if st.status == "old":
        return KeyFace(colors.TERM_NA, ctx.t("EXT\nOLD"))
    return KeyFace(colors.TERMINALS, ctx.t("TERM"), icon="terminal")


def _home_face(ctx):
    snap = _snap(ctx)
    if snap is None:
        return _unavailable(ctx)
    return KeyFace(
        colors.TERMINALS, f"{ctx.t('TERM')}\n{len(snap['terminals'])}",
        icon="terminal",
    )


def _more_face(ctx, index, pages):
    return KeyFace(colors.MORE, f"{ctx.t('MORE')}\n{index + 1}/{pages}")


# -------------------------------------------------------------- the list


def _keys(geo):
    """BACK on key 0, the terminals after it; None under two keys."""
    if geo.total_keys < 2:
        return None
    return {"back": 0, "slots": list(range(1, geo.total_keys))}


def _paging(ctx):
    st = ctx.state()
    return pager.paging(len(_terminals(ctx)), ctx.keys["slots"], st.offset)


def _render(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    st = ctx.state()
    items = _terminals(ctx)
    faces = {k["back"]: KeyFace(colors.BACK, ctx.t("BACK"))}
    if _snap(ctx) is None:
        faces[k["slots"][0]] = _unavailable(ctx)
    elif not items:
        faces[k["slots"][0]] = KeyFace(colors.TERM_NA, ctx.t("NO\nTERMS"))
    keys, more, first, index, pages = _paging(ctx)
    st.offset = first
    if more is not None:
        faces[more] = _more_face(ctx, index, pages)
    for key, t in zip(keys, items[first:]):
        faces[key] = terminal_face(t)
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _terminal_at(ctx, key):
    """The terminal the list shows at `key`, None for another key."""
    keys, _, first, _, _ = _paging(ctx)
    if key not in keys:
        return None
    at = first + keys.index(key)
    items = _terminals(ctx)
    return items[at] if at < len(items) else None


def _focus(dbus, log, tid):
    """FocusWindowById(tid), then the terminals read again, so the keys
    show the new focus at once: (answer, read_terminals result)."""
    r = dbus.call("FocusWindowById", tid, timeout=CALL_TIMEOUT_SEC)
    if not r.true:
        log(f"FocusWindowById dbus: {r.stdout} {r.stderr}")
    return r.true, read_terminals(dbus, log)


def _answered(what):
    """then() of a job that answers (ok, read_terminals result): keep
    the read, flash ERR when the call failed."""

    def then(ctx, result, error):
        if error is not None:
            ctx.flash(False, f"{what} failed: {error!r}")
        else:
            ok, read = result
            _store(ctx, read)
            if not ok:
                ctx.flash(False, f"{what} failed")
        ctx.render()

    return then


def _start_focus(ctx, tid):
    dbus, log = ctx.dbus, ctx.log
    ctx.run_blocking(lambda: _focus(dbus, log, tid),
                     _answered(f"FocusWindowById({tid})"))


def _handle(ctx, key):
    k = ctx.keys
    if not k or key == k["back"]:
        ctx.home()
        return
    st = ctx.state()
    items = _terminals(ctx)
    _, more, _, _, _ = _paging(ctx)
    if more is not None and key == more:
        st.offset = pager.next_offset(len(items), k["slots"], st.offset)
        ctx.render()
        return
    t = _pressed_terminal(ctx, key)
    if t is not None:
        _start_focus(ctx, t["id"])


def _holds(ctx, key):
    """A terminal key holds, while the terminals are known. The
    terminal it shows is kept as `state().pressed` (key, id), for the
    tap or the hold that ends this press."""
    st = ctx.state()
    st.pressed = None
    t = _terminal_at(ctx, key) if ctx.keys and st.status == "ok" else None
    if t is None:
        return False
    st.pressed = (key, t["id"])
    return True


def _pressed_terminal(ctx, key):
    """The terminal a press of `key` acts on: the one `_holds` kept
    for that key, or the one the key shows when none was kept. None,
    with an ERR flash, when the kept one has no window any more."""
    st = ctx.state()
    pressed, st.pressed = st.pressed, None
    if pressed is None or pressed[0] != key:
        return _terminal_at(ctx, key)
    t = _find(ctx, pressed[1])
    if t is None:
        ctx.log(f"terminal {pressed[1]} closed during the press")
        ctx.flash(False)
        ctx.render()
    return t


def _hold(ctx, key):
    """Open the menu of the terminal held."""
    t = _pressed_terminal(ctx, key)
    if t is None:
        return
    st = ctx.state()
    st.menu_id = t["id"]
    st.menu_offset = 0
    ctx.goto(MENU)


# -------------------------------------------------------------- the menu


def _menu_keys(geo):
    """BACK, the preview on a deck of MENU_PREVIEW_KEYS keys or more,
    RENAME, NO COLOR, then the palette; None under MENU_MIN_KEYS
    keys."""
    total = geo.total_keys
    if total < MENU_MIN_KEYS:
        return None
    keys = iter(range(1, total))
    preview = next(keys) if total >= MENU_PREVIEW_KEYS else None
    return {"back": 0, "preview": preview, "rename": next(keys),
            "none": next(keys), "slots": list(keys)}


def _palette(ctx):
    snap = _snap(ctx)
    return snap["palette"] if snap else []


def _menu_paging(ctx):
    st = ctx.state()
    return pager.paging(len(_palette(ctx)), ctx.keys["slots"],
                        st.menu_offset)


def _menu_terminal(ctx):
    return _find(ctx, ctx.state().menu_id)


def _gone(ctx):
    """The terminal of the menu has no window any more: a snapshot was
    read and does not list it."""
    return _snap(ctx) is not None and _menu_terminal(ctx) is None


def _menu_render(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    st = ctx.state()
    t = _menu_terminal(ctx)
    current = t["hex"] if t else None
    faces = {k["back"]: KeyFace(colors.BACK, ctx.t("BACK"))}
    if k["preview"] is not None:
        faces[k["preview"]] = (
            terminal_face(t) if t else _unavailable(ctx)
        )
    faces[k["rename"]] = KeyFace(
        colors.TERM_RENAME if t else colors.TERM_NA, ctx.t("RENAME")
    )
    faces[k["none"]] = KeyFace(
        colors.TERM_NO_COLOR, ctx.t("NO\nCOLOR"),
        extra_draw=_frame(colors.ICON_WHITE) if current == "" else None,
    )
    palette = _palette(ctx)
    keys, more, first, index, pages = _menu_paging(ctx)
    st.menu_offset = first
    if more is not None:
        faces[more] = _more_face(ctx, index, pages)
    for key, p in zip(keys, palette[first:]):
        framed = p["hex"].lower() == (current or "").lower()
        faces[key] = KeyFace(
            p["rgb"], "",
            extra_draw=_frame(colors.mark_on(p["rgb"])) if framed else None,
        )
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _rename(dbus, log, tid):
    """RenameTerminal(tid): the extension's dialog for that terminal."""
    r = dbus.call("RenameTerminal", tid, timeout=CALL_TIMEOUT_SEC)
    if not r.true:
        log(f"RenameTerminal dbus: {r.stdout} {r.stderr}")
    return r.true


def _renamed(ctx, ok, error):
    if error is not None or not ok:
        ctx.flash(False, "RenameTerminal failed"
                  + (f": {error!r}" if error is not None else ""))
    else:
        ctx.flash(True)
    ctx.render()


def _set_color(dbus, log, tid, color):
    """SetTerminalColor(tid, color), then the terminals read again:
    (answer, read_terminals result)."""
    r = dbus.call("SetTerminalColor", tid, color, timeout=CALL_TIMEOUT_SEC)
    if not r.true:
        log(f"SetTerminalColor dbus: {r.stdout} {r.stderr}")
    return r.true, read_terminals(dbus, log)


def _menu_handle(ctx, key):
    k = ctx.keys
    if not k or key == k["back"] or _gone(ctx):
        ctx.goto(PAGE)
        return
    st = ctx.state()
    tid = st.menu_id
    t = _menu_terminal(ctx)
    dbus, log = ctx.dbus, ctx.log
    if t is None:
        return
    if key == k["preview"]:
        _start_focus(ctx, tid)
        return
    if key == k["rename"]:
        ctx.run_blocking(lambda: _rename(dbus, log, tid), _renamed)
        return
    if key == k["none"]:
        color = ""
    else:
        palette = _palette(ctx)
        keys, more, first, _, _ = _menu_paging(ctx)
        if more is not None and key == more:
            st.menu_offset = pager.next_offset(
                len(palette), k["slots"], st.menu_offset
            )
            ctx.render()
            return
        if key not in keys or first + keys.index(key) >= len(palette):
            return
        color = palette[first + keys.index(key)]["hex"]
    ctx.run_blocking(
        lambda: _set_color(dbus, log, tid, color),
        _answered(f"SetTerminalColor({tid})"),
    )


def _menu_tick(ctx, now):
    """Leave for the list once the terminal's window is gone."""
    if _gone(ctx):
        ctx.goto(PAGE)


# ------------------------------------------------------------ home button


def _home_press(ctx):
    ctx.state().offset = 0
    ctx.goto(PAGE)


def _setup(ctx):
    st = ctx.state()
    st.snap = None
    st.status = None
    st.offset = 0
    st.menu_id = None
    st.menu_offset = 0
    st.pressed = None


PLUGIN = Plugin(
    api=PLUGIN_API,
    setup=_setup,
    pages=[
        Page(PAGE, _keys, _render, _handle, holds=_holds, hold=_hold),
        Page(MENU, _menu_keys, _menu_render, _menu_handle, tick=_menu_tick,
             period=0.5),
    ],
    home_button=HomeButton(115, face=_home_face, press=_home_press),
    polls=[Poll(POLL_SEC, _shown, _read, _store)],
)
