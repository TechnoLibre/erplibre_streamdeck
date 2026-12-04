# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Every colour of the deck, as RGB tuples, the helpers that turn the
extension's colours into them, and the one that picks a mark readable
on any of them.

The name of a colour is read as `colors.<NAME>`."""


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


def luminance(rgb):
    """The relative luminance of `rgb`, 0 (black) to 1 (white), as
    WCAG 2 defines it."""

    def linear(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


# Above this luminance, black contrasts with a colour more than white.
MARK_LUMINANCE = 0.179


def mark_on(rgb):
    """The colour of a frame or line drawn over `rgb`: MARK_DARK on a
    light colour, ICON_WHITE on a dark one, whichever contrasts more."""
    return MARK_DARK if luminance(rgb) > MARK_LUMINANCE else ICON_WHITE


EMPTY = (20, 20, 30)
GRID = (40, 60, 100)
# The tiling grid's stripes: an even row is orange, an odd row blue, and
# an even column the stronger shade of its row's colour, dark enough
# for the white "c,r" label. Rows and columns count from 0, as the
# keys' "c,r" labels do: the first row (index 0) is even.
# GRID_<row>_<column>.
GRID_EVEN_EVEN = (170, 90, 20)
GRID_EVEN_ODD = (130, 68, 15)
GRID_ODD_EVEN = (40, 80, 150)
GRID_ODD_ODD = (30, 60, 112)
# The focused window drawn over the tiling grid: a light grey laid over
# a key's colour at plugins.tiling.WINDOW_ALPHA, or outlining its part
# of the SELECTED key.
TILE_WINDOW = (200, 200, 200)
SELECTED = (0, 180, 255)
TITLE = (0, 80, 160)
TIMER_TITLE = (120, 60, 0)
TIMER_RUNNING = (0, 160, 40)
TIMER_PAUSED = (50, 70, 110)
BACK = (60, 60, 60)
REFRESH = (80, 80, 110)
NEW = (140, 80, 160)
RESET = (180, 100, 0)
CONFIRM = (0, 180, 40)
CANCEL = (180, 0, 0)
EXPORT = (0, 120, 140)
DEV_RELOAD = (160, 40, 120)
SOUND_TITLE = (100, 60, 180)
VOL = (40, 120, 200)
MIC = (150, 100, 50)
MUTE_ON = (200, 0, 0)
MUTE_OFF = (0, 180, 40)
# A sound device picker: the default device, and the others.
SOUND_DEFAULT = (0, 150, 80)
SOUND_DEVICE = (50, 60, 85)
LAYOUT_TITLE = (80, 150, 80)
SAVE = (180, 140, 0)
LOAD_FILLED = (0, 150, 80)
LOAD_EMPTY = (60, 60, 60)
LAYOUT_OPT_ON = (0, 130, 170)
LAYOUT_OPT_OFF = (60, 60, 60)
A11Y_TITLE = (180, 160, 60)
FONT_STEP = (140, 110, 60)
FONT_RESET = (80, 60, 160)
BT_TITLE = (0, 100, 200)
BT_ON = (0, 150, 220)
BT_OFF = (60, 60, 60)
BT_NA = (100, 40, 40)
TR_TITLE = (160, 90, 200)
REC_ON = (200, 30, 30)
REC_OFF = (60, 60, 60)
BACKEND = (90, 130, 80)
OUTPUT = (50, 110, 150)
LLM_OFF = (60, 60, 60)
LLM_ON = (140, 60, 160)
OK = (0, 200, 60)
ERR = (200, 0, 0)
BUSY = (90, 90, 40)
# The ring of a long press (render.hold_ring): the arc that fills, the
# dark edge under it that keeps it seen on a light key, and the dim
# circle it fills over.
HOLD = (255, 255, 255)
HOLD_EDGE = (0, 0, 0)
HOLD_TRACK = (90, 90, 90)
# A frame or line over a light colour (mark_on).
MARK_DARK = (20, 20, 20)
CLAUDE_ACTIVE = (46, 125, 50)     # green
CLAUDE_WORKING = (0, 131, 143)    # cyan / teal
CLAUDE_AWAIT_STOP = (212, 160, 23)  # yellow
CLAUDE_AWAIT_NOTIFY = (198, 40, 40)  # red
MPV_ACTIVE = (40, 100, 180)  # blue
TODO_TERMINAL = (140, 90, 50)  # warm tan, distinct from claude/mpv
# The TODO home key: a red grey, apart from the TIMER key's brown.
TODO_TITLE = (112, 72, 76)
ICON_WHITE = (255, 255, 255)
ICON_RED = (220, 30, 30)
TEXT_SHADOW = (0, 0, 0)
# Resources page: its home button, the GEAR and MORE keys, and the
# gauges. GAUGE_OK, GAUGE_WARN and GAUGE_CRIT follow system_resources'
# level() ("ok", "warn", "crit"); GAUGE_NA is a gauge without a value.
RES_TITLE = (30, 120, 110)
GEAR = (70, 70, 90)
MORE = (70, 90, 130)
GAUGE_TRACK = (45, 45, 58)
GAUGE_OK = (0, 170, 70)
GAUGE_WARN = (230, 140, 0)
GAUGE_CRIT = (210, 30, 30)
GAUGE_NA = (110, 110, 110)
GAUGE_CHOSEN = (0, 70, 120)
# The corner of a gauge whose press opens something (gauge.press_mark).
GAUGE_PRESS = (235, 235, 245)
# Surveillance and doctor: the home button, and the faces of a probe or
# a problem by its state. SURV_OK is a probe that found nothing, dim;
# SURV_UNKNOWN one never probed; SURV_SHOW the SHOW key of a group.
SURV_TITLE = (50, 70, 110)
SURV_BROKEN = (190, 30, 30)
SURV_DEGRADED = (215, 120, 0)
SURV_OK = (25, 55, 40)
SURV_UNKNOWN = (38, 38, 46)
SURV_HISTORY = (60, 70, 130)
SURV_SHOW = (40, 95, 120)
REPAIR_MANUAL = (70, 70, 85)
# Workspaces: the home button before the first read, without an answer,
# the RENAME key, and the colour that stands for the theme's (a
# workspace without a colour of its own).
WS_TITLE = (60, 90, 120)
WS_NA = (70, 60, 60)
WS_RENAME = (120, 90, 30)
WS_THEME = (150, 150, 170)
# Info: its home button, an item key, an item not read yet or not
# available, and a disabled GNOME Shell extension on the extensions
# page. An item's state shows in the colours of Surveillance
# (ui/problems.state_color).
INFO_TITLE = (100, 50, 90)
INFO_ITEM = (45, 50, 70)
INFO_NA = (38, 38, 46)
# Terminals: the home button, a button without an answer, a terminal
# without a colour of its own, the RENAME key and the NO COLOR key of
# its menu.
TERMINALS = (40, 70, 60)
TERM_NA = (70, 60, 60)
TERM_PLAIN = (120, 130, 140)
TERM_RENAME = (120, 90, 30)
TERM_NO_COLOR = (60, 60, 70)
INFO_EXT_OFF = (75, 75, 82)
# The extension page of Info: ENABLE, DISABLE (red while it waits for
# its confirming press, CANCEL), PREFS, and PREFS OPEN (orange, as a
# degraded Surveillance group) while another preferences window is open.
INFO_EXT_ENABLE = (30, 110, 50)
INFO_EXT_DISABLE = (120, 70, 30)
INFO_EXT_PREFS = (50, 70, 120)
INFO_EXT_PREFS_OPEN = SURV_DEGRADED
