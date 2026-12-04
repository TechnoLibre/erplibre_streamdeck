# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Gauge faces: a share of a range drawn on one key, with the value in
large type and its label in small type.

draw_gauge() is an extra_draw painter (draw, w, h). Every position is a
fraction of the key's width or height, so a key of any size shows the
same picture scaled, and a recording ImageDraw sees the same calls on
every run. `part` is the filled share, from 0 to 1, or None for a gauge
without a value, drawn as its empty track.

Three styles, STYLES:

- "bar": a vertical bar over the whole key, filled from the bottom;
- "ring": an arc of RING_SWEEP degrees, open at the bottom, filled
  clockwise from its lower left end;
- "line": a thin bar along the bottom edge, filled from the left.

The text follows the display style (render.STYLE.font_scale) and
shrinks until it fits the key's width.

A gauge whose press opens something carries press_mark, a triangle in
its upper right corner, so that it reads as a button among gauges that
only show a value."""

from erplibre_streamdeck.ui import colors, render

STYLES = ("bar", "ring", "line")
DEFAULT_STYLE = "bar"
# The English label of each style, for ui/i18n.t.
STYLE_LABELS = {"bar": "BAR", "ring": "RING", "line": "LINE"}
# system_resources.level() -> fill colour.
LEVEL_COLORS = {
    "ok": colors.GAUGE_OK,
    "warn": colors.GAUGE_WARN,
    "crit": colors.GAUGE_CRIT,
    "na": colors.GAUGE_NA,
}
# The ring starts at RING_START degrees (PIL counts clockwise from
# 3 o'clock) and covers RING_SWEEP.
RING_START = 135
RING_SWEEP = 270
# Text sizes, as a share of the key height before the font scale.
VALUE_SIZE = 0.28
LABEL_SIZE = 0.13
MIN_FONT = 6
TEXT_WIDTH = 0.88
# The sides of press_mark's triangle, as a share of the shorter side.
PRESS_SIZE = 0.22


def style_or_default(value):
    """`value` when it names a style of STYLES, DEFAULT_STYLE otherwise
    (absent, mistyped, or not a string)."""
    return value if value in STYLES else DEFAULT_STYLE


def level_color(level):
    """The fill colour of a system_resources.level() answer; GAUGE_NA
    for any other value."""
    return LEVEL_COLORS.get(level, colors.GAUGE_NA)


def _clamp(part):
    """`part` bounded to [0, 1]; None stays None."""
    if part is None:
        return None
    return max(0.0, min(1.0, float(part)))


def _font(draw, text, share, w, h):
    """The font of `text` at `share` of the key height, times the font
    scale, made smaller until the text is at most TEXT_WIDTH of the key
    width; MIN_FONT at least. Returns (font, width, height) of the
    text."""
    size = max(MIN_FONT, int(round(h * share * render.STYLE.font_scale)))
    while True:
        font = render.load_label_font(size)
        box = draw.textbbox((0, 0), text, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
        if tw <= w * TEXT_WIDTH or size <= MIN_FONT:
            return font, tw, th
        size -= 1


def _text(draw, w, h, text, share, cx, cy):
    """`text` centred on (cx, cy), each line on its own, white over a
    one-pixel shadow, as render.set_key draws a label. Nothing for an
    empty text."""
    if not text:
        return
    font, tw, th = _font(draw, text, share, w, h)
    x, y = int(round(cx - tw / 2)), int(round(cy - th / 2))
    draw.text(
        (x + 1, y + 1), text, fill=colors.TEXT_SHADOW, font=font,
        align="center",
    )
    draw.text(
        (x, y), text, fill=colors.ICON_WHITE, font=font, align="center"
    )


def edge(draw, w, h, part, color, top=0.86, bottom=0.94):
    """A thin horizontal gauge between `top` and `bottom` (shares of the
    height), from 0.10 to 0.90 of the width, filled from the left: the
    "line" style's bar."""
    x0, x1 = w * 0.10, w * 0.90
    y0, y1 = h * top, h * bottom
    draw.rectangle((x0, y0, x1, y1), fill=colors.GAUGE_TRACK)
    part = _clamp(part)
    if part:
        draw.rectangle((x0, y0, x0 + (x1 - x0) * part, y1), fill=color)


def _bar(draw, w, h, part, color, value, label):
    x0, y0, x1, y1 = w * 0.08, h * 0.06, w * 0.92, h * 0.94
    draw.rectangle((x0, y0, x1, y1), fill=colors.GAUGE_TRACK)
    if part:
        draw.rectangle((x0, y1 - (y1 - y0) * part, x1, y1), fill=color)
    _text(draw, w, h, value, VALUE_SIZE, w / 2, h * 0.40)
    _text(draw, w, h, label, LABEL_SIZE, w / 2, h * 0.75)


def _ring(draw, w, h, part, color, value, label):
    cx, cy = w / 2, h * 0.46
    r = min(w, h) * 0.38
    box = (cx - r, cy - r, cx + r, cy + r)
    stroke = max(3, int(round(min(w, h) * 0.09)))
    end = RING_START + RING_SWEEP
    draw.arc(box, RING_START, end, fill=colors.GAUGE_TRACK, width=stroke)
    if part:
        draw.arc(
            box, RING_START, RING_START + RING_SWEEP * part,
            fill=color, width=stroke,
        )
    _text(draw, w, h, value, VALUE_SIZE * 0.85, cx, cy)
    # The opening of the ring holds one line only.
    _text(draw, w, h, label.replace("\n", " "), LABEL_SIZE, cx, h * 0.86)


def _line(draw, w, h, part, color, value, label):
    edge(draw, w, h, part, color)
    _text(draw, w, h, label, LABEL_SIZE, w / 2, h * 0.20)
    _text(draw, w, h, value, VALUE_SIZE, w / 2, h * 0.52)


_PAINTERS = {"bar": _bar, "ring": _ring, "line": _line}


def press_mark(draw, w, h):
    """A GAUGE_PRESS right triangle in the upper right corner, its two
    sides PRESS_SIZE of the key's shorter side, over a one-pixel
    shadow along its long side."""
    side = min(w, h) * PRESS_SIZE
    draw.polygon(
        [(w - side - 1, 0), (w, 0), (w, side + 1)], fill=colors.TEXT_SHADOW
    )
    draw.polygon([(w - side, 0), (w, 0), (w, side)], fill=colors.GAUGE_PRESS)


def draw_gauge(
    draw, w, h, style, part, color, value="", label="", pressable=False
):
    """Paint a gauge of `style` (style_or_default) filled to `part` in
    `color`, with `value` large and `label` small; either text may hold
    a line break. `pressable` adds press_mark over it."""
    painter = _PAINTERS[style_or_default(style)]
    painter(draw, w, h, _clamp(part), color, value, label)
    if pressable:
        press_mark(draw, w, h)


def painter(style, part, color, value="", label="", pressable=False):
    """draw_gauge with these arguments, as a KeyFace extra_draw."""

    def paint(draw, w, h):
        draw_gauge(draw, w, h, style, part, color, value, label, pressable)

    return paint
