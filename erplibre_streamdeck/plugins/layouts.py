# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Window layouts: three slots saved from and applied to the extension,
stored in layouts.json.

A save asks the extension's CaptureLayout for every window with its
screen (connector, index, name, size) and its rectangle on that screen;
a load hands the saved records to RestoreLayout, which puts each window
back on its own screen even when the screens were rearranged. An
extension older than its contract 1.10 lacks both: the save then reads
ListWindows and the load calls ApplyLayout, as before.

Two options, two toggle keys of the page, kept in settings.json and
passed with each call:
- `layout_workspaces` (default on, what every load did before it):
  a load also puts each window back on its workspace; off, the windows
  stay on the workspaces they are on;
- `layout_terminals` (default off): a save also records the folder of
  each terminal window's shells, and a load reopens a saved terminal
  that is closed, in its folder, before placing it.

The preview of a filled slot draws one frame per screen its windows
were on, laid out as the screens were, each with its windows; a slot
saved before the screens were recorded draws its windows in one
frame."""

import json
import re
from datetime import datetime

from erplibre_streamdeck import jsonfile, paths
from erplibre_streamdeck.plugin import (
    PLUGIN_API, Fixture, HomeButton, KeyFace, Page, Plugin,
)
from erplibre_streamdeck.ui import colors, render

NUM_LAYOUT_SLOTS = 3

# The keys of the two options in settings.json, and their defaults.
WORKSPACES_SETTING = "layout_workspaces"
TERMINALS_SETTING = "layout_terminals"
DEFAULTS = {WORKSPACES_SETTING: True, TERMINALS_SETTING: False}
DEFAULTS_OPTIONS = {"workspaces": True, "terminals": False}


def _layouts_load():
    try:
        with open(paths.LAYOUTS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"slots": {}}


def _layouts_save(data):
    jsonfile.write_atomic(paths.LAYOUTS_FILE, data)


def _decode_windows(payload, log, method):
    """The list a JSON answer holds; [] for anything else."""
    try:
        data = json.loads(payload) if payload else []
    except ValueError as e:
        log(f"{method} answer: {e}")
        return []
    return data if isinstance(data, list) else []


def _list_windows_dbus(dbus, log, terminals=False):
    """Every window, from CaptureLayout (with the terminals' folders
    when `terminals`), or from ListWindows on an extension that lacks
    it. Returns a list of dicts, [] on failure."""
    try:
        options = json.dumps({"terminals": bool(terminals)})
        r = dbus.call("CaptureLayout", options, timeout=10)
        if r.lacks("CaptureLayout"):
            r = dbus.call("ListWindows", timeout=3)
            method = "ListWindows"
        else:
            method = "CaptureLayout"
        if not r.ok:
            log(f"{method} dbus: {r.stderr}")
            return []
        return _decode_windows(r.string, log, method)
    except Exception as e:
        log(f"ListWindows error: {e}")
        return []


def _matched(r):
    m = re.search(r"\((-?\d+),\)", r.stdout.strip())
    return int(m.group(1)) if m else 0


def _apply_layout_dbus(dbus, log, windows, options=None):
    """Restore window records via D-Bus: RestoreLayout with the options
    ({workspaces, terminals}), or ApplyLayout on an extension that lacks
    it, which always moves the windows to their workspaces. Returns the
    number of windows the extension placed or reopens."""
    opts = {**DEFAULTS_OPTIONS, **(options or {})}
    try:
        payload = json.dumps({
            "windows": windows,
            "workspaces": bool(opts["workspaces"]),
            "terminals": bool(opts["terminals"]),
        })
        r = dbus.call("RestoreLayout", payload, timeout=10)
        method = "RestoreLayout"
        if r.lacks("RestoreLayout"):
            r = dbus.call("ApplyLayout", json.dumps(windows), timeout=10)
            method = "ApplyLayout"
        if not r.ok:
            log(f"{method} dbus: {r.stderr}")
            return 0
        return _matched(r)
    except Exception as e:
        log(f"ApplyLayout error: {e}")
        return 0


def _options(ctx):
    """{workspaces, terminals} from settings.json; a missing or
    non-boolean value takes its default."""
    data = ctx.settings.load()
    if not isinstance(data, dict):
        data = {}
    out = {}
    for setting, default in DEFAULTS.items():
        value = data.get(setting)
        out[setting] = value if isinstance(value, bool) else default
    return {
        "workspaces": out[WORKSPACES_SETTING],
        "terminals": out[TERMINALS_SETTING],
    }


def _toggle(ctx, setting):
    """Flips option `setting` in settings.json, reloaded right before,
    so the other keys stay as they are."""
    data = ctx.settings.load()
    if not isinstance(data, dict):
        data = {}
    value = data.get(setting)
    current = value if isinstance(value, bool) else DEFAULTS[setting]
    data[setting] = not current
    ctx.settings.save(data)


def _save_layout_slot(dbus, log, slot_id, terminals=False):
    """Store the live windows in a slot of layouts.json; False when the
    extension lists none. `terminals` asks for the terminals' folders.
    Runs outside the lock: only `dbus`, `log` and the file, which the
    plugin's other callables cannot write while this job keeps it
    busy."""
    windows = _list_windows_dbus(dbus, log, terminals)
    if not windows:
        return False
    data = _layouts_load()
    data.setdefault("slots", {})[str(slot_id)] = {
        "saved_at": datetime.now().strftime("%H:%M"),
        "count": len(windows),
        "windows": windows,
    }
    _layouts_save(data)
    return True


def _slot_windows(slot_id):
    """The window records saved in a slot; None when the slot is
    empty."""
    slot = _layouts_load().get("slots", {}).get(str(slot_id))
    if not slot:
        return None
    return slot.get("windows") or []


def _load_layout(dbus, log, windows, options=None):
    """Restore saved window records; True when one was placed. Runs
    outside the lock: only `dbus` and `log`."""
    return _apply_layout_dbus(dbus, log, windows, options) > 0


def _flash_then(reason):
    """then() of a layout job: flash OK on a truthy result, else ERR
    with `reason` in the journal; renders the page shown."""

    def then(ctx, ok, error):
        if ok and error is None:
            ctx.flash(True)
        else:
            ctx.flash(False, reason)
        ctx.render()

    return then


def _start_load(ctx, slot, reason):
    """Apply a slot as a job; its windows are read here, under the
    lock. An empty slot flashes ERR without a job."""
    windows = _slot_windows(slot)
    if windows is None:
        ctx.flash(False, reason)
        ctx.render()
        return
    dbus, log = ctx.dbus, ctx.log
    options = _options(ctx)
    ctx.run_blocking(
        lambda: _load_layout(dbus, log, windows, options),
        _flash_then(reason),
    )


def _delete_layout_slot(slot_id):
    data = _layouts_load()
    slots = data.get("slots", {})
    if str(slot_id) not in slots:
        return False
    del slots[str(slot_id)]
    _layouts_save(data)
    return True


WINDOW_OUTLINE = (220, 220, 220)
WINDOW_FILL = (60, 90, 130)
SCREEN_OUTLINE = (150, 150, 150)
SCREEN_FILL = (25, 25, 35)


def _screen_key(win):
    """The identity of a record's screen: its connector, else its index;
    None for a record without a screen of known size."""
    screen = win.get("screen")
    rect = win.get("rect")
    if not isinstance(screen, dict) or not isinstance(rect, dict):
        return None
    if not screen.get("w") or not screen.get("h"):
        return None
    return screen.get("connector") or f"#{screen.get('index')}"


def screens_of(windows):
    """The screens of saved records, as {key: (x, y, w, h)}: each
    screen's origin is its window's absolute position less its position
    on the screen. None when a record has no screen (a slot saved before
    the screens were recorded)."""
    screens = {}
    for win in windows:
        key = _screen_key(win)
        if key is None:
            return None
        rect = win["rect"]
        screen = win["screen"]
        screens.setdefault(key, (
            win.get("x", 0) - rect.get("x", 0),
            win.get("y", 0) - rect.get("y", 0),
            screen["w"], screen["h"],
        ))
    return screens


def _fit(boxes, w, h, margin):
    """Scale and offset that fit the union of `boxes` ((x, y, w, h))
    centred in a w x h canvas less `margin`: (scale, ox, oy, bx0,
    by0)."""
    cw = max(1, w - 2 * margin)
    ch = max(1, h - 2 * margin)
    bx0 = min(b[0] for b in boxes)
    by0 = min(b[1] for b in boxes)
    bw = max(1, max(b[0] + b[2] for b in boxes) - bx0)
    bh = max(1, max(b[1] + b[3] for b in boxes) - by0)
    scale = min(cw / bw, ch / bh)
    ox = margin + (cw - bw * scale) / 2
    oy = margin + (ch - bh * scale) / 2
    return scale, ox, oy, bx0, by0


def _draw_windows(draw, windows, at, scale):
    """Each window, bottom of the stack first, as a filled rectangle."""
    for win in sorted(windows, key=lambda v: v.get("stacking", 0)):
        x, y = at(win.get("x", 0), win.get("y", 0))
        rw = max(2, win.get("w", 0) * scale)
        rh = max(2, win.get("h", 0) * scale)
        draw.rectangle(
            (x, y, x + rw, y + rh),
            outline=WINDOW_OUTLINE, width=1, fill=WINDOW_FILL,
        )


def _draw_layout_preview(draw, w, h, windows, slot_num=None):
    """Render a thumbnail of saved layout windows on a button-sized
    canvas. Records that carry their screen draw one frame per screen,
    placed as the screens were arranged, with their windows inside;
    otherwise the box is computed from the windows themselves, which
    keeps the preview readable when only a part of the screen is
    used."""
    if not windows:
        return
    margin = 2
    screens = screens_of(windows)
    boxes = list(screens.values()) if screens else [
        (v.get("x", 0), v.get("y", 0), v.get("w", 0), v.get("h", 0))
        for v in windows
    ]
    scale, ox, oy, bx0, by0 = _fit(boxes, w, h, margin)

    def at(x, y):
        return ox + (x - bx0) * scale, oy + (y - by0) * scale

    if screens:
        for sx, sy, sw, sh in screens.values():
            x, y = at(sx, sy)
            draw.rectangle(
                (x, y, x + max(2, sw * scale), y + max(2, sh * scale)),
                outline=SCREEN_OUTLINE, width=1, fill=SCREEN_FILL,
            )
    _draw_windows(draw, windows, at, scale)
    if slot_num is not None:
        font = render.load_label_font(14)
        draw.text((3, 1), str(slot_num), fill=(255, 220, 0), font=font)


def _keys(geo):
    """Layout page keys: back at 0, the workspaces and terminals toggles
    at 1 and 2, then SAVE / LOAD / DELETE rows of three slots. Needs
    >= 4 cols and >= 3 rows, else None; the DELETE row needs a fourth
    row."""
    if geo.cols < 4 or geo.rows < 3:
        return None
    c = geo.cols
    return {
        "back": 0,
        "workspaces": 1,
        "terminals": 2,
        "save": [c + 1 + i for i in range(NUM_LAYOUT_SLOTS)],
        "load": [2 * c + 1 + i for i in range(NUM_LAYOUT_SLOTS)],
        "delete": (
            [3 * c + 1 + i for i in range(NUM_LAYOUT_SLOTS)]
            if geo.rows >= 4 else []
        ),
    }


def _render_layout(ctx):
    lk = ctx.keys
    if not lk:
        render.too_small(ctx)
        return

    data = _layouts_load()
    slots = data.get("slots", {})
    # Each entry: (color, label, extra_draw_or_None)
    assignments = {lk["back"]: (colors.BACK, ctx.t("BACK"), None)}
    opts = _options(ctx)
    for name, label in (("workspaces", "WKSP"), ("terminals", "TERM")):
        on = opts[name]
        assignments[lk[name]] = (
            colors.LAYOUT_OPT_ON if on else colors.LAYOUT_OPT_OFF,
            ctx.t(f"{label}\n{'ON' if on else 'OFF'}"), None,
        )
    for i, save_key in enumerate(lk["save"]):
        assignments[save_key] = (
            colors.SAVE, f"{ctx.t('SAVE')}\n{i + 1}", None)
    for i, load_key in enumerate(lk["load"]):
        slot = slots.get(str(i + 1))
        if slot:
            windows = slot.get("windows") or []
            slot_num = i + 1

            def _make_preview(_windows, _num):
                return lambda d, w, h: _draw_layout_preview(
                    d, w, h, _windows, slot_num=_num,
                )

            assignments[load_key] = (
                colors.LOAD_FILLED, "",
                _make_preview(windows, slot_num),
            )
        else:
            assignments[load_key] = (
                colors.LOAD_EMPTY, f"LOAD {i + 1}\n{ctx.t('EMPTY')}", None,
            )
    for i, del_key in enumerate(lk["delete"]):
        if str(i + 1) in slots:
            assignments[del_key] = (colors.CANCEL, f"DEL {i + 1}", None)
        else:
            assignments[del_key] = (colors.EMPTY, "", None)
    for key in range(ctx.geo.total_keys):
        if key in assignments:
            color, label, extra = assignments[key]
            ctx.set_key(key, color, label, extra_draw=extra)
        else:
            ctx.set_key(key, colors.EMPTY, "")


def _handle_layout(ctx, key):
    lk = ctx.keys
    if not lk:
        ctx.home()
        return
    if key == lk["back"]:
        ctx.home()
        return
    if key == lk["workspaces"]:
        _toggle(ctx, WORKSPACES_SETTING)
        ctx.render()
        return
    if key == lk["terminals"]:
        _toggle(ctx, TERMINALS_SETTING)
        ctx.render()
        return
    if key in lk["save"]:
        slot = lk["save"].index(key) + 1
        dbus, log = ctx.dbus, ctx.log
        terminals = _options(ctx)["terminals"]
        ctx.run_blocking(
            lambda: _save_layout_slot(dbus, log, slot, terminals),
            _flash_then(f"layout save slot {slot} failed"),
        )
        return
    if key in lk["load"]:
        slot = lk["load"].index(key) + 1
        _start_load(ctx, slot, f"layout load slot {slot} failed")
        return
    if key in lk["delete"]:
        slot = lk["delete"].index(key) + 1
        if str(slot) not in _layouts_load().get("slots", {}):
            return  # empty slot: no-op
        ctx.state().delete_pending = slot
        ctx.goto("layout_delete_confirm")


def _render_confirm(ctx):
    slot = ctx.state().delete_pending or "?"
    total = ctx.geo.total_keys
    mid_key = total // 2
    for key in range(total):
        if key == 0:
            ctx.set_key(key, colors.CANCEL, ctx.t("CANCEL"))
        elif key == total - 1:
            ctx.set_key(key, colors.CONFIRM, ctx.t("OK"))
        elif key == mid_key - 1 and ctx.geo.cols >= 3:
            ctx.set_key(key, colors.EMPTY, ctx.t("DELETE"))
        elif key == mid_key and ctx.geo.cols >= 3:
            ctx.set_key(key, colors.EMPTY, f"SLOT\n{slot}?")
        elif key == mid_key:
            ctx.set_key(key, colors.EMPTY, f"DEL\n{slot}?")
        else:
            ctx.set_key(key, colors.EMPTY, "")


def _handle_confirm(ctx, key):
    st = ctx.state()
    if key == 0:
        # Cancel
        st.delete_pending = None
        ctx.goto("layout")
        return
    if key == ctx.geo.total_keys - 1:
        # Confirm
        slot = st.delete_pending
        ok = _delete_layout_slot(slot) if slot else False
        st.delete_pending = None
        if ok:
            ctx.flash(True)
        else:
            ctx.flash(False, f"layout delete slot {slot} failed")
        ctx.goto("layout")
    # Other keys ignored (force explicit choice)


def _shortcut_place(geo, home_keys):
    """The three slot shortcuts: last row, starting under the LAYOUT
    key; none when the LAYOUT key is absent, the three do not fit in
    the row, or the deck has fewer than three rows. On a two-row deck
    the last row is the one right under the buttons, where the mic
    takes the first key and the SURV fixture the last: the shortcuts
    would lose a slot there, so the LAYOUT page alone loads them."""
    lk = home_keys.get("layouts", -1)
    if lk < 0 or geo.rows < 3 or lk + NUM_LAYOUT_SLOTS > geo.cols:
        return []
    base = (geo.rows - 1) * geo.cols + lk
    return [base + i for i in range(NUM_LAYOUT_SLOTS)]


def _shortcut_face(ctx, key, index):
    slot = index + 1
    if str(slot) not in _layouts_load().get("slots", {}):
        return None
    return KeyFace(colors.LOAD_FILLED, f"*\n{slot}")


def _shortcut_press(ctx, key, index):
    slot = index + 1
    if str(slot) not in _layouts_load().get("slots", {}):
        return
    _start_load(ctx, slot, f"layout shortcut load slot {slot} failed")


def _setup(ctx):
    ctx.state().delete_pending = None


PLUGIN = Plugin(
    api=PLUGIN_API,
    setup=_setup,
    pages=[
        Page("layout", _keys, _render_layout, _handle_layout),
        Page(
            "layout_delete_confirm", lambda geo: {},
            _render_confirm, _handle_confirm,
        ),
    ],
    home_button=HomeButton(
        50,
        face=lambda ctx: KeyFace(
            colors.LAYOUT_TITLE, ctx.t("LAYOUT"), icon="layout"
        ),
        press=lambda ctx: ctx.goto("layout"),
    ),
    fixtures=[
        Fixture(20, _shortcut_place, _shortcut_face, _shortcut_press)
    ],
)
