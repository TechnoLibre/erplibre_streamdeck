# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Tiling: pick two corners on the deck grid, the focused window is
tiled to that box by the extension's TileWindow method.

Each key of the page stands for one cell of the work area of the focused
window's monitor: key k is column k % cols and row k // cols, which its
"c,r" label shows counted from 0. The keys are striped by the parity of
that row and column (grid_color), as the label reads them: even rows
orange, odd rows blue, even columns the stronger shade; the first
corner picked shows SELECTED until the second ends the pick.

The focused window shows over the grid: each key its rectangle covers,
fully or in part, gets the covered fraction of its face filled with
TILE_WINDOW laid over the key's colour at WINDOW_ALPHA (coverage). On
the SELECTED key the fraction is outlined in TILE_WINDOW instead: a
blend over SELECTED's blue no longer reads as grey, and a fill would hide
which key is selected. A poll reads it every POLL_SEC while the page
shows, away from the lock:
GetFocusedWindowRect (the extension's contract 1.8), or, from an
extension that lacks it, GetFocusedWindowId, ListWindows and
GetMonitorGeometry. That fallback maps the window on the primary
monitor's work area, so a window on another monitor shows displaced, or
not at all once it covers no cell. Without an answer no window shows.
Opening the page and a tile drop the last read: the window may have
moved since, and the next poll reads it again.

The page goes back home after TILING_IDLE_TIMEOUT_SEC without a press;
the last key counts the whole seconds left in its lower right corner
(countdown_left), repainted by the tick each time the number changes.

Keys past cols x rows (the touch points of a deck that reports them as
keys) are no cell: a press there does nothing."""

import json
import re
import sys
import time

from erplibre_streamdeck import dbus as dbus_mod
from erplibre_streamdeck.plugin import (
    PLUGIN_API, HomeButton, KeyFace, Page, Plugin, Poll, RepeatLog,
)
from erplibre_streamdeck.ui import colors, render

PAGE = "tiling"
# A half-started selection drops back home after this much inactivity.
TILING_IDLE_TIMEOUT_SEC = 5.0
POLL_SEC = 1.0
CALL_TIMEOUT_SEC = 2
# The share of TILE_WINDOW in the colour of a key the window covers:
# the key's stripe still shows through as a tint under a grey wash, and
# the label keeps its shadow.
WINDOW_ALPHA = 0.55
# gdbus's printing of GetMonitorGeometry's (iiii) answer.
_GEOMETRY = re.compile(r"^\((-?\d+), (-?\d+), (-?\d+), (-?\d+)\)$")


def _log(msg):
    """Context.log's line, for the poll's read, which has no Context."""
    print(f"[erplibre-home] tiling: {msg}", file=sys.stderr, flush=True)


_POLL_LOG = RepeatLog(_log, "Tiling")


# ------------------------------------------------------------------ model


def grid_color(col, row):
    """The stripe colour of the cell (col, row), indexes from 0 as
    its "c,r" label shows them, so index 0 is an even row or column: an
    even row is orange, an odd row blue, and an even column the
    stronger shade of its row's colour (colors.GRID_<row>_<column>)."""
    even_row = row % 2 == 0
    even_col = col % 2 == 0
    if even_row:
        return colors.GRID_EVEN_EVEN if even_col else colors.GRID_EVEN_ODD
    return colors.GRID_ODD_EVEN if even_col else colors.GRID_ODD_ODD


def blend(base, over, alpha):
    """`over` laid on `base` at opacity `alpha`, each component rounded:
    a key's face is one flat colour, so the blend is too."""
    return tuple(
        round(b * (1 - alpha) + o * alpha) for b, o in zip(base, over)
    )


def _rect(value):
    """(x, y, width, height) of a {"x", "y", "width", "height"} object
    of integers, the size positive; None otherwise."""
    if not isinstance(value, dict):
        return None
    out = tuple(value.get(k) for k in ("x", "y", "width", "height"))
    if any(type(v) is not int for v in out) or out[2] <= 0 or out[3] <= 0:
        return None
    return out


def parse_focus(data):
    """The GetFocusedWindowRect answer `data` (decoded JSON) as
    {"window": rect, "area": rect}, each (x, y, width, height); None
    when no window has the focus or the answer is not one."""
    if not isinstance(data, dict) or data.get("ok") is not True:
        return None
    window, area = _rect(data.get("window")), _rect(data.get("workArea"))
    if window is None or area is None:
        return None
    return {"window": window, "area": area}


def _read_fallback(dbus, log):
    """The focused window from an extension older than 1.8: its id,
    its entry of ListWindows and the primary monitor's work area; None
    when one of the three is missing."""
    r = dbus.call("GetFocusedWindowId", timeout=CALL_TIMEOUT_SEC)
    wid = r.string if r.ok else None
    if not r.ok:
        log(f"GetFocusedWindowId dbus: {r.stderr}")
    if not wid:
        return None
    r = dbus.call("ListWindows", timeout=CALL_TIMEOUT_SEC)
    if not r.ok:
        log(f"ListWindows dbus: {r.stderr}")
        return None
    try:
        windows = json.loads(r.string or "")
    except ValueError:
        windows = None
    if not isinstance(windows, list):
        log(f"ListWindows answer unreadable: {r.stdout}")
        return None
    entry = next(
        (w for w in windows
         if isinstance(w, dict) and str(w.get("id")) == wid),
        None,
    )
    if entry is None:
        return None
    window = _rect({"x": entry.get("x"), "y": entry.get("y"),
                    "width": entry.get("w"), "height": entry.get("h")})
    r = dbus.call("GetMonitorGeometry", timeout=CALL_TIMEOUT_SEC)
    if not r.ok:
        log(f"GetMonitorGeometry dbus: {r.stderr}")
        return None
    m = _GEOMETRY.match(r.stdout)
    area = _rect(dict(zip(("x", "y", "width", "height"),
                          map(int, m.groups())))) if m else None
    if window is None or area is None:
        return None
    return {"window": window, "area": area}


def read_focus(dbus, log):
    """The focused window and its work area (parse_focus), or None. An
    extension that lacks GetFocusedWindowRect (Reply.lacks, in any
    locale of the Shell) is answered by _read_fallback."""
    r = dbus.call("GetFocusedWindowRect", timeout=CALL_TIMEOUT_SEC)
    if r.lacks("GetFocusedWindowRect"):
        return _read_fallback(dbus, log)
    if not r.ok:
        log(f"GetFocusedWindowRect dbus: {r.stderr}")
        return None
    try:
        data = json.loads(r.string or "")
    except ValueError:
        log(f"GetFocusedWindowRect answer unreadable: {r.stdout}")
        return None
    return parse_focus(data)


def coverage(window, area, cols, rows):
    """Key -> (x0, y0, x1, y1), the part of that key's cell the window
    covers, as fractions of the cell from its top-left corner; keys the
    window misses are absent. `window` and `area` are (x, y, width,
    height); cell (c, r) is the c-th of `cols` equal columns and r-th
    of `rows` equal rows of `area`. The part of a window outside the
    area covers nothing."""
    wx0, wy0, ww, wh = window
    wx1, wy1 = wx0 + ww, wy0 + wh
    ax, ay, aw, ah = area
    cw, chh = aw / cols, ah / rows
    out = {}
    for r in range(rows):
        cy0 = ay + r * chh
        y0, y1 = max(wy0, cy0), min(wy1, cy0 + chh)
        if y1 <= y0:
            continue
        for c in range(cols):
            cx0 = ax + c * cw
            x0, x1 = max(wx0, cx0), min(wx1, cx0 + cw)
            if x1 <= x0:
                continue
            out[r * cols + c] = (
                (x0 - cx0) / cw, (y0 - cy0) / chh,
                (x1 - cx0) / cw, (y1 - cy0) / chh,
            )
    return out


def _window_draw(frac, color, outline=False):
    """extra_draw filling the fraction `frac` (x0, y0, x1, y1) of a key
    with `color`, or, with `outline`, drawing its border in `color`,
    one 24th of the key's width thick and at least 2 px; a sliver keeps
    one pixel, so a covered key shows it."""

    def draw_window(draw, w, h):
        x0, y0 = round(frac[0] * w), round(frac[1] * h)
        x1 = max(round(frac[2] * w), x0 + 1)
        y1 = max(round(frac[3] * h), y0 + 1)
        box = (x0, y0, x1 - 1, y1 - 1)
        if outline:
            draw.rectangle(box, outline=color, width=max(2, w // 24))
        else:
            draw.rectangle(box, fill=color)

    return draw_window


def countdown_left(last_touch, now):
    """The whole seconds left before the idle timeout sends the page
    home, rounded up so the count reads 5 … 1; None when no countdown
    runs (`last_touch` 0)."""
    if last_touch <= 0:
        return None
    left = TILING_IDLE_TIMEOUT_SEC - (now - last_touch)
    return max(1, int(-(-left // 1)))


def _countdown_draw(seconds):
    """extra_draw writing `seconds` in the lower right corner of a key,
    white over a one-pixel shadow, a third of the key's height."""

    def draw_countdown(draw, w, h):
        text = str(seconds)
        font = render.load_label_font(max(8, h // 3))
        box = draw.textbbox((0, 0), text, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
        x = w - tw - max(2, w // 18) - box[0]
        y = h - th - max(2, h // 18) - box[1]
        draw.text((x + 1, y + 1), text, fill=colors.TEXT_SHADOW, font=font)
        draw.text((x, y), text, fill=colors.ICON_WHITE, font=font)

    return draw_countdown


def _both(first, second):
    """extra_draw running `first` (or nothing when None), then
    `second`."""

    def draw_both(draw, w, h):
        if first is not None:
            first(draw, w, h)
        second(draw, w, h)

    return draw_both


# ------------------------------------------------------------------ page


def _setup(ctx):
    st = ctx.state()
    st.corner1 = None
    st.last_touch = 0.0
    st.focus = None


def _tile_via_dbus(dbus, log, grid_cols, grid_rows, c1, r1, c2, r2):
    """Ask the extension to tile the focused window onto the box
    (c1, r1)-(c2, r2) of a grid_cols x grid_rows grid. Runs outside the
    lock: only `dbus` and `log`."""
    try:
        r = dbus.call(
            "TileWindow", grid_cols, grid_rows, c1, r1, c2, r2, timeout=3
        )
        if r.true:
            return True
        log(f"Tiler dbus: {r.stdout} {r.stderr}")
        return False
    except Exception as e:
        log(f"Tiler dbus error: {e}")
        return False


def _render(ctx):
    st = ctx.state()
    cols, rows = ctx.geo.cols, ctx.geo.rows
    focus = st.focus
    left = countdown_left(st.last_touch, time.monotonic())
    st.countdown_shown = left
    last = ctx.geo.total_keys - 1
    cover = (
        coverage(focus["window"], focus["area"], cols, rows)
        if focus else {}
    )
    for key in range(ctx.geo.total_keys):
        r = key // cols
        c = key % cols
        selected = (c, r) == st.corner1
        if selected:
            color, text = colors.SELECTED, "1"
        else:
            color, text = grid_color(c, r), f"{c},{r}"
        extra = None
        if key in cover and selected:
            extra = _window_draw(cover[key], colors.TILE_WINDOW, outline=True)
        elif key in cover:
            extra = _window_draw(
                cover[key], blend(color, colors.TILE_WINDOW, WINDOW_ALPHA)
            )
        if key == last and left is not None:
            extra = _both(extra, _countdown_draw(left))
        ctx.set_key(key, color, text, extra_draw=extra)


def _handle(ctx, key):
    if not 0 <= key < ctx.geo.total_keys:
        return
    st = ctx.state()
    # Bump the inactivity timer so the auto-cancel does not fire while
    # the user is actively picking corners.
    st.last_touch = time.monotonic()
    cols = ctx.geo.cols
    col = key % cols
    row = key // cols
    if st.corner1 is None:
        st.corner1 = (col, row)
        ctx.render()
        return
    rows = ctx.geo.rows
    c1 = min(st.corner1[0], col)
    r1 = min(st.corner1[1], row)
    c2 = max(st.corner1[0], col)
    r2 = max(st.corner1[1], row)
    # The selection ends with this press: the idle timeout has nothing
    # left to cancel once the job hands its result back, and the window
    # read before the tile no longer is where it was.
    st.last_touch = 0.0
    st.corner1 = None
    st.focus = None
    dbus, log = ctx.dbus, ctx.log

    def done(ctx, ok, error):
        if ok and error is None:
            ctx.flash(True)
        else:
            ctx.flash(
                False,
                f"TileWindow({cols}x{rows} "
                f"{c1},{r1}-{c2},{r2}) failed via D-Bus",
            )
        ctx.home()

    ctx.run_blocking(
        lambda: _tile_via_dbus(dbus, log, cols, rows, c1, r1, c2, r2),
        done,
    )


def _tick(ctx, now):
    """Idle too long while picking corners: drop back home without
    touching the focused window. The delay runs from the last press,
    so the tick runs every pass."""
    st = ctx.state()
    if (
        st.last_touch > 0
        and now - st.last_touch >= TILING_IDLE_TIMEOUT_SEC
    ):
        st.corner1 = None
        st.last_touch = 0.0
        ctx.home()
        return
    # The countdown on the last key: repaint when its number changes.
    if countdown_left(st.last_touch, now) != getattr(
        st, "countdown_shown", None
    ):
        ctx.render()


def _press(ctx):
    st = ctx.state()
    st.corner1 = None
    st.focus = None
    st.last_touch = time.monotonic()
    ctx.goto(PAGE)


# ------------------------------------------------------------------ poll


def _shown(ctx):
    """The page shows and the extension's interface is present."""
    return ctx.page == PAGE and ctx.dbus_ok


def _read():
    """The poll's read, without Context or lock."""
    with _POLL_LOG.watch() as log:
        return read_focus(dbus_mod, log)


def _store(ctx, focus):
    """Keep a read_focus result; True when the window drawn changes."""
    st = ctx.state()
    changed = st.focus != focus
    st.focus = focus
    return changed


PLUGIN = Plugin(
    api=PLUGIN_API,
    setup=_setup,
    pages=[
        Page(PAGE, lambda geo: {}, _render, _handle, _tick, 0.0)
    ],
    home_button=HomeButton(
        10,
        face=lambda ctx: KeyFace(
            colors.TITLE, ctx.t("TILE"), icon="tile"
        ),
        press=_press,
    ),
    polls=[Poll(POLL_SEC, _shown, _read, _store)],
)
