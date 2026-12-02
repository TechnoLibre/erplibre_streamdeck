#!/usr/bin/env python3
# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The Tiling plugin: the stripes of its grid, the focused window drawn
over it, and how that window is read.

The page is pinned by the tiling__* goldens of
test_erplibre_streamdeck_pages; this file checks what a golden does not
show: the parity rule of the stripes, the mapping of a window on the
cells, the answers refused, the fallback of an older extension and the
lock the poll reads without."""

import contextlib
import json
import io
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import streamdeck_stubs as S  # noqa: E402

S.install()
from erplibre_streamdeck import kernel as K  # noqa: E402
from erplibre_streamdeck.dbus import Reply  # noqa: E402
from erplibre_streamdeck.plugin import Geometry, LoadedPlugin  # noqa: E402
from erplibre_streamdeck.plugins import tiling as T  # noqa: E402
from erplibre_streamdeck.ui import colors, render  # noqa: E402

AREA = (0, 32, 1920, 1048)
RECT_ANSWER = {
    "ok": True, "id": "7",
    "window": {"x": 0, "y": 200, "width": 1100, "height": 500},
    "workArea": {"x": 0, "y": 32, "width": 1920, "height": 1048},
    "monitor": 0, "maximized": 0, "fullscreen": False,
}
UNKNOWN = (
    "GDBus.Error:org.freedesktop.DBus.Error.UnknownMethod: Méthode "
    "« GetFocusedWindowRect » inconnue"
)


def ok(stdout):
    return Reply(0, stdout.strip(), "")


def string(payload):
    return ok(S.gvariant_string(payload))


class FakeDbus:
    """dbus.call's stand-in: answers by method, records the calls and
    whether `lock` was held at each."""

    def __init__(self, lock=None, **replies):
        self.replies = replies
        self.lock = lock
        self.calls = []
        self.held = []

    def call(self, method, *args, timeout=3):
        self.calls.append(method)
        if self.lock is not None:
            self.held.append(self.lock.locked())
        return self.replies.get(method, Reply(1, "", "no answer"))


def read(dbus):
    lines = []
    return T.read_focus(dbus, lines.append), lines


class StripeTest(unittest.TestCase):
    def test_the_first_row_and_column_are_even(self):
        """Counted from 0 as the keys' "c,r" labels show them: label
        0 is even, the stronger shade."""
        self.assertEqual(colors.GRID_EVEN_EVEN, T.grid_color(0, 0))
        self.assertEqual(colors.GRID_EVEN_ODD, T.grid_color(1, 0))
        self.assertEqual(colors.GRID_ODD_EVEN, T.grid_color(0, 1))
        self.assertEqual(colors.GRID_ODD_ODD, T.grid_color(1, 1))
        self.assertEqual(T.grid_color(0, 0), T.grid_color(2, 2))
        self.assertEqual(T.grid_color(1, 1), T.grid_color(7, 3))

    def test_even_rows_are_orange_odd_rows_blue(self):
        for r, g, b in (colors.GRID_EVEN_EVEN, colors.GRID_EVEN_ODD):
            self.assertGreater(r, g)
            self.assertGreater(g, b)
        for r, g, b in (colors.GRID_ODD_EVEN, colors.GRID_ODD_ODD):
            self.assertGreater(b, g)
            self.assertGreater(g, r)

    def test_an_even_column_is_the_stronger_shade_of_its_row(self):
        for weaker, stronger in (
            (colors.GRID_EVEN_ODD, colors.GRID_EVEN_EVEN),
            (colors.GRID_ODD_ODD, colors.GRID_ODD_EVEN),
        ):
            for a, b in zip(weaker, stronger):
                self.assertLess(a, b)

    def test_the_white_label_stays_readable(self):
        """Every stripe gives the white "c,r" label a WCAG contrast of
        at least 3:1, the bound for bold text."""
        def luminance(color):
            def linear(c):
                c /= 255
                return c / 12.92 if c <= 0.04045 else (
                    (c + 0.055) / 1.055) ** 2.4
            r, g, b = (linear(c) for c in color)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b

        for stripe in (colors.GRID_ODD_ODD, colors.GRID_ODD_EVEN,
                       colors.GRID_EVEN_ODD, colors.GRID_EVEN_EVEN):
            contrast = 1.05 / (luminance(stripe) + 0.05)
            self.assertGreaterEqual(contrast, 3.0, stripe)

    def test_blend(self):
        self.assertEqual((0, 0, 0), T.blend((0, 0, 0), (255, 140, 0), 0))
        self.assertEqual(
            (255, 140, 0), T.blend((0, 0, 0), (255, 140, 0), 1)
        )
        self.assertEqual(
            (100, 100, 100),
            T.blend((0, 0, 0), (200, 200, 200), 0.5),
        )

    def test_the_window_reads_as_a_grey_wash_on_every_stripe(self):
        """Over each stripe the window is lighter than the stripe and
        closer to grey: its components spread less than the stripe's,
        while the stripe's tint still shows."""
        for stripe in (colors.GRID_ODD_ODD, colors.GRID_ODD_EVEN,
                       colors.GRID_EVEN_ODD, colors.GRID_EVEN_EVEN):
            over = T.blend(stripe, colors.TILE_WINDOW, T.WINDOW_ALPHA)
            self.assertGreater(sum(over), sum(stripe), stripe)
            spread = max(over) - min(over)
            self.assertLess(spread, max(stripe) - min(stripe), stripe)
            self.assertGreater(spread, 0, stripe)


class CoverageTest(unittest.TestCase):
    def test_a_window_covers_its_cells_in_full_or_in_part(self):
        # 2x2 cells of 960 x 524; the window ends in the middle of
        # column 1 and of row 0.
        window = (0, 32, 1440, 262)
        self.assertEqual(
            {0: (0.0, 0.0, 1.0, 0.5), 1: (0.0, 0.0, 0.5, 0.5)},
            T.coverage(window, AREA, 2, 2),
        )

    def test_the_part_off_the_work_area_covers_nothing(self):
        # Above the top bar and past the right edge.
        window = (1440, 0, 1000, 300)
        self.assertEqual(
            {1: (0.5, 0.0, 1.0, 268 / 524)},
            T.coverage(window, AREA, 2, 2),
        )

    def test_a_maximized_window_covers_every_key(self):
        cover = T.coverage(AREA, AREA, 8, 4)
        self.assertEqual(set(range(32)), set(cover))
        for frac in cover.values():
            self.assertEqual((0.0, 0.0, 1.0, 1.0), frac)

    def test_a_fullscreen_window_covers_every_key(self):
        monitor = (0, 0, 1920, 1080)
        cover = T.coverage(monitor, AREA, 5, 3)
        self.assertEqual(set(range(15)), set(cover))

    def test_an_edge_on_a_cell_border_covers_only_one_side(self):
        self.assertEqual(
            [0], sorted(T.coverage((0, 32, 960, 1048), AREA, 2, 1))
        )

    def test_a_window_elsewhere_covers_nothing(self):
        self.assertEqual({}, T.coverage((1920, 0, 800, 600), AREA, 5, 3))

    def test_the_key_of_a_cell_counts_row_by_row(self):
        # The cell at column 1, row 2 of a 5x3 grid is key 11.
        cover = T.coverage((400, 750, 100, 100), AREA, 5, 3)
        self.assertEqual([11], list(cover))

    def test_the_drawing_fills_the_covered_fraction(self):
        draw = S.FakeDraw()
        T._window_draw((0.0, 0.5, 0.25, 1.0), (1, 2, 3))(draw, 72, 72)
        self.assertEqual(
            [["rectangle", [0, 36, 17, 71], {"fill": [1, 2, 3]}]], draw.ops
        )

    def test_an_outline_scales_with_the_key(self):
        draw = S.FakeDraw()
        T._window_draw((0.5, 0.0, 1.0, 1.0), (1, 2, 3), outline=True)(
            draw, 120, 120
        )
        self.assertEqual(
            [["rectangle", [60, 0, 119, 119],
              {"outline": [1, 2, 3], "width": 5}]], draw.ops
        )
        draw = S.FakeDraw()
        T._window_draw((0.0, 0.0, 1.0, 1.0), (1, 2, 3), outline=True)(
            draw, 40, 40
        )
        self.assertEqual(2, draw.ops[0][-1]["width"])

    def test_a_sliver_keeps_one_pixel(self):
        draw = S.FakeDraw()
        T._window_draw((0.999, 0.0, 1.0, 1.0), (1, 2, 3))(draw, 72, 72)
        self.assertEqual(
            [["rectangle", [72, 0, 72, 71], {"fill": [1, 2, 3]}]], draw.ops
        )


class ReadTest(unittest.TestCase):
    def test_an_answer_gives_the_window_and_its_work_area(self):
        dbus = FakeDbus(GetFocusedWindowRect=string(
            json.dumps(RECT_ANSWER)))
        focus, lines = read(dbus)
        self.assertEqual(
            {"window": (0, 200, 1100, 500), "area": AREA}, focus
        )
        self.assertEqual(["GetFocusedWindowRect"], dbus.calls)
        self.assertEqual([], lines)

    def test_no_focused_window_draws_none(self):
        dbus = FakeDbus(GetFocusedWindowRect=string('{"ok": false}'))
        self.assertEqual((None, []), read(dbus))

    def test_what_is_not_an_answer_is_refused(self):
        def answer(**change):
            data = dict(RECT_ANSWER, **change)
            return {k: v for k, v in data.items() if v is not None}

        for data in (
            None, [], {}, answer(ok=1), answer(window=None),
            answer(workArea={"x": 0, "y": 0, "width": 0, "height": 9}),
            answer(window={"x": 0, "y": 0, "width": 9.5, "height": 9}),
            answer(window={"x": "0", "y": 0, "width": 9, "height": 9}),
            answer(window={"x": True, "y": 0, "width": 9, "height": 9}),
        ):
            self.assertIsNone(T.parse_focus(data), data)

    def test_an_unreadable_answer_is_written(self):
        dbus = FakeDbus(GetFocusedWindowRect=string("not json"))
        focus, lines = read(dbus)
        self.assertIsNone(focus)
        self.assertEqual(1, len(lines))

    def test_a_failure_that_is_no_missing_method_has_no_fallback(self):
        dbus = FakeDbus(GetFocusedWindowRect=Reply(1, "", "Timeout"))
        focus, lines = read(dbus)
        self.assertIsNone(focus)
        self.assertEqual(["GetFocusedWindowRect"], dbus.calls)
        self.assertIn("Timeout", lines[0])

    def old(self, **replies):
        base = dict(
            GetFocusedWindowRect=Reply(1, "", UNKNOWN),
            GetFocusedWindowId=string("7"),
            ListWindows=string(json.dumps([
                {"id": "3", "x": 0, "y": 0, "w": 10, "h": 10},
                {"id": "7", "x": 960, "y": 32, "w": 960, "h": 524},
            ])),
            GetMonitorGeometry=ok("(0, 32, 1920, 1048)"),
        )
        base.update(replies)
        return FakeDbus(**base)

    def test_an_older_extension_is_read_by_the_fallback(self):
        dbus = self.old()
        focus, lines = read(dbus)
        self.assertEqual(
            {"window": (960, 32, 960, 524), "area": AREA}, focus
        )
        self.assertEqual(
            ["GetFocusedWindowRect", "GetFocusedWindowId", "ListWindows",
             "GetMonitorGeometry"],
            dbus.calls,
        )
        self.assertEqual([], lines)

    def test_the_fallback_without_a_focused_window_draws_none(self):
        dbus = self.old(GetFocusedWindowId=string(""))
        self.assertEqual((None, []), read(dbus))
        self.assertNotIn("ListWindows", dbus.calls)

    def test_the_fallback_without_the_window_listed_draws_none(self):
        dbus = self.old(GetFocusedWindowId=string("99"))
        self.assertIsNone(read(dbus)[0])
        self.assertNotIn("GetMonitorGeometry", dbus.calls)

    def test_the_fallback_refuses_an_unreadable_geometry(self):
        for answer in (ok("(0, 32)"), ok("(0, 32, 0, 1048)"),
                       Reply(1, "", "gone")):
            dbus = self.old(GetMonitorGeometry=answer)
            self.assertIsNone(read(dbus)[0], answer)

    def test_the_fallback_refuses_an_unreadable_window_list(self):
        for answer in (string("{}"), string("nope"), Reply(1, "", "x")):
            dbus = self.old(ListWindows=answer)
            focus, lines = read(dbus)
            self.assertIsNone(focus)
            self.assertEqual(1, len(lines))


def ctx_for(cols=5, rows=3, page=T.PAGE, dbus_ok=True):
    """A Context stand-in of the tiling plugin, recording its keys."""
    st = types.SimpleNamespace()
    ctx = types.SimpleNamespace(
        geo=Geometry(cols, rows, cols * rows), page=page, dbus_ok=dbus_ok,
        keys={}, gone=[], renders=[],
    )
    ctx.state = lambda: st
    ctx.set_key = lambda key, color, text="", icon=None, extra_draw=None: (
        ctx.keys.__setitem__(key, (color, text, extra_draw))
    )
    ctx.goto = ctx.gone.append
    ctx.render = lambda: T._render(ctx)
    T._setup(ctx)
    return ctx, st


class PageTest(unittest.TestCase):
    def test_a_covered_key_keeps_its_colour_and_label(self):
        ctx, st = ctx_for(2, 2)
        st.focus = {"window": (0, 32, 1440, 262), "area": AREA}
        T._render(ctx)
        color, text, extra = ctx.keys[1]
        self.assertEqual((colors.GRID_EVEN_ODD, "1,0"), (color, text))
        draw = S.FakeDraw()
        extra(draw, 72, 72)
        self.assertEqual(
            [["rectangle", [0, 0, 35, 35], {"fill": list(T.blend(
                colors.GRID_EVEN_ODD, colors.TILE_WINDOW, T.WINDOW_ALPHA
            ))}]],
            draw.ops,
        )
        self.assertIsNone(ctx.keys[2][2])
        self.assertIsNone(ctx.keys[3][2])

    def test_the_window_stays_over_the_first_corner(self):
        ctx, st = ctx_for(2, 2)
        st.focus = {"window": AREA, "area": AREA}
        T._handle(ctx, 0)
        color, text, extra = ctx.keys[0]
        self.assertEqual((colors.SELECTED, "1"), (color, text))
        self.assertTrue(all(ctx.keys[k][2] for k in range(4)))
        # Outlined in TILE_WINDOW itself: a blend over SELECTED's blue
        # no longer reads as grey, and a fill would hide the selection.
        draw = S.FakeDraw()
        extra(draw, 72, 72)
        self.assertEqual(
            [["rectangle", [0, 0, 71, 71],
              {"outline": list(colors.TILE_WINDOW), "width": 3}]],
            draw.ops,
        )

    def test_no_read_draws_no_window(self):
        ctx, _ = ctx_for()
        T._render(ctx)
        self.assertTrue(all(v[2] is None for v in ctx.keys.values()))

    def test_a_key_past_the_grid_is_no_cell(self):
        ctx, st = ctx_for(4, 2)
        T._handle(ctx, 8)
        T._handle(ctx, 9)
        self.assertIsNone(st.corner1)
        self.assertEqual({}, ctx.keys)

    def test_opening_the_page_and_a_tile_drop_the_last_read(self):
        ctx, st = ctx_for()
        st.focus = {"window": AREA, "area": AREA}
        T._press(ctx)
        self.assertIsNone(st.focus)
        self.assertEqual([T.PAGE], ctx.gone)
        st.focus = {"window": AREA, "area": AREA}
        ctx.dbus, ctx.log = None, print
        ctx.run_blocking = lambda work, then: None
        T._handle(ctx, 0)
        T._handle(ctx, 14)
        self.assertIsNone(st.focus)

    def test_the_poll_runs_only_while_the_page_shows(self):
        self.assertTrue(T._shown(ctx_for()[0]))
        self.assertFalse(T._shown(ctx_for(page="idle")[0]))
        self.assertFalse(T._shown(ctx_for(dbus_ok=False)[0]))

    def test_store_says_when_the_window_drawn_changes(self):
        ctx, st = ctx_for()
        focus = {"window": AREA, "area": AREA}
        self.assertTrue(T._store(ctx, focus))
        self.assertFalse(T._store(ctx, dict(focus)))
        self.assertTrue(T._store(ctx, None))
        self.assertIsNone(st.focus)


class CountdownTest(unittest.TestCase):
    def test_the_seconds_left_count_down_from_the_timeout(self):
        self.assertIsNone(T.countdown_left(0.0, 100.0))
        start = 100.0
        self.assertEqual(5, T.countdown_left(start, start))
        self.assertEqual(5, T.countdown_left(start, start + 0.4))
        self.assertEqual(4, T.countdown_left(start, start + 1.0))
        self.assertEqual(1, T.countdown_left(start, start + 4.9))
        # Past the timeout the tick sends the page home; the count
        # never reads 0.
        self.assertEqual(1, T.countdown_left(start, start + 9.0))

    def texts(self, extra):
        draw = S.FakeDraw()
        extra(draw, 72, 72)
        return [op[2] for op in draw.ops if op[0] == "text"]

    def test_the_last_key_shows_the_countdown_bottom_right(self):
        clock = S.FakeClock()
        with mock.patch("time.monotonic", clock.monotonic):
            ctx, st = ctx_for(3, 2)
            st.last_touch = clock.now
            T._render(ctx)
            self.assertEqual(["5", "5"], self.texts(ctx.keys[5][2]))
            self.assertTrue(all(ctx.keys[k][2] is None for k in range(5)))
            draw = S.FakeDraw()
            ctx.keys[5][2](draw, 72, 72)
            shadow, text = [op for op in draw.ops if op[0] == "text"]
            # Lower right: past the middle of the key on both axes.
            self.assertGreater(text[1][0], 36)
            self.assertGreater(text[1][1], 36)
            self.assertEqual(list(colors.ICON_WHITE), text[3]["fill"])
            self.assertEqual(
                [text[1][0] + 1, text[1][1] + 1], shadow[1]
            )
            # The tick repaints once the number changes, not before.
            rendered = []
            ctx.render = lambda: (rendered.append(1), T._render(ctx))
            clock.advance(0.5)
            T._tick(ctx, clock.now)
            self.assertEqual([], rendered)
            clock.advance(0.6)
            T._tick(ctx, clock.now)
            self.assertEqual([1], rendered)
            self.assertEqual(["4", "4"], self.texts(ctx.keys[5][2]))

    def test_the_countdown_joins_the_window_drawn_on_the_last_key(self):
        clock = S.FakeClock()
        with mock.patch("time.monotonic", clock.monotonic):
            ctx, st = ctx_for(2, 2)
            st.focus = {"window": AREA, "area": AREA}
            st.last_touch = clock.now
            T._render(ctx)
            draw = S.FakeDraw()
            ctx.keys[3][2](draw, 72, 72)
            self.assertEqual(
                ["rectangle", "text", "text"], [op[0] for op in draw.ops]
            )

    def test_no_countdown_once_the_page_went_home(self):
        clock = S.FakeClock()
        with mock.patch("time.monotonic", clock.monotonic):
            ctx, st = ctx_for(3, 2)
            ctx.home = lambda: ctx.gone.append("idle")
            st.last_touch = clock.now
            clock.advance(T.TILING_IDLE_TIMEOUT_SEC)
            T._tick(ctx, clock.now)
            self.assertEqual(["idle"], ctx.gone)
            self.assertEqual(0.0, st.last_touch)


class PollLockTest(unittest.TestCase):
    """The poll reads the extension with the kernel lock released, and
    its store, under the lock, redraws the page."""

    def test_read_without_the_lock_then_draw(self):
        clock = S.FakeClock()
        deck = S.FakeDeck(5, 3)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch("time.monotonic", clock.monotonic))
        stack.enter_context(mock.patch("time.sleep", clock.sleep))
        stack.enter_context(
            mock.patch.object(render, "set_key", S.recorder())
        )
        stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
        fake_bus = types.SimpleNamespace(available=lambda: True)
        with mock.patch.object(K, "dbus_mod", fake_bus):
            kernel = K.Kernel(deck, [LoadedPlugin(
                "tiling", T.PLUGIN, "repo", Path("tiling.py")
            )], alerts_path=None)
        dbus = FakeDbus(
            lock=kernel.lock,
            GetFocusedWindowRect=string(json.dumps(
                RECT_ANSWER)),
        )
        stack.enter_context(mock.patch.object(T, "dbus_mod", dbus))
        with kernel.lock:
            kernel.goto(T.PAGE)
        kernel.step(clock.now)
        self.assertEqual(["GetFocusedWindowRect"], dbus.calls)
        self.assertEqual([False], dbus.held)
        self.assertEqual(
            {"window": (0, 200, 1100, 500), "area": AREA},
            kernel.state("tiling").focus,
        )
        screen = deck.rendering()
        self.assertEqual(4, len(screen[0]))  # drawn with the window
        self.assertEqual(3, len(screen[14]))  # past the window
        # Home again: the poll stops.
        with kernel.lock:
            kernel.goto("idle")
        clock.advance(T.POLL_SEC)
        kernel.step(clock.now)
        self.assertEqual(1, len(dbus.calls))


if __name__ == "__main__":
    unittest.main()
