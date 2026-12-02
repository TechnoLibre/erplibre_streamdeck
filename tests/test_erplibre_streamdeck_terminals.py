#!/usr/bin/env python3
# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The Terminals plugin.

The pages are pinned by the terminals__* and terminal_menu__* goldens of
test_erplibre_streamdeck_pages; this file checks what a golden does not
show: how a ListTerminals answer is read and refused, how a failed call
is told apart, how GetWorkspaces gives each terminal its workspace's
colour and place and what a failed one leaves, the calls each action
makes, the faces' colours and lines, the menu's keys by deck size, and
the French of its labels."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import streamdeck_stubs as S  # noqa: E402

S.install()
from erplibre_streamdeck.dbus import Reply  # noqa: E402
from erplibre_streamdeck.plugin import Geometry  # noqa: E402
from erplibre_streamdeck.plugins import terminals as T  # noqa: E402
from erplibre_streamdeck.ui import colors, i18n, icons  # noqa: E402

ANSWER = {
    "palette": [
        {"name": "Blue", "color": "#62a0ea"},
        {"name": "Broken", "color": "blue"},
        {"name": "Red", "color": "#f66151"},
    ],
    "terminals": [
        {"id": "12", "app": "ptyxis", "label": "Build",
         "color": "#57e389", "workspace": 0, "focused": False},
        {"id": "31", "app": "kgx", "label": "", "color": "",
         "workspace": 1, "focused": True},
        {"id": "7", "app": "kgx", "label": "Console", "color": "",
         "workspace": None, "focused": False},
    ],
}
# GetWorkspaces of a grid of one row: the first workspace blue, the
# second in the theme's colour.
WORKSPACES = {
    "active": 0, "count": 2,
    "workspaces": [
        {"index": 0, "name": "Mail", "color": "#62a0ea", "label": "Mail",
         "row": 0, "col": 0, "place": "R1C1"},
        {"index": 1, "name": "Code", "color": "", "label": "Code",
         "row": 0, "col": 1, "place": "R1C2"},
    ],
}
BLUE = (0x62, 0xA0, 0xEA)


class FakeDbus:
    """dbus.call's stand-in: answers by method, records the calls."""

    def __init__(self, **replies):
        self.replies = replies
        self.calls = []

    def call(self, method, *args, timeout=3):
        self.calls.append((method, args, timeout))
        return self.replies[method]


def answer(data):
    return Reply(0, S.gvariant_string(json.dumps(data)).strip())


def terminals(**replies):
    """read_terminals' terminals, GetWorkspaces answering WORKSPACES
    unless `replies` says otherwise; with the calls made."""
    dbus = FakeDbus(**dict({"ListTerminals": answer(ANSWER),
                            "GetWorkspaces": answer(WORKSPACES)},
                           **replies))
    result = T.read_terminals(dbus, lambda msg: None)
    return result, dbus.calls


class SnapshotTest(unittest.TestCase):
    def test_an_answer_is_read_in_the_extension_s_order(self):
        snap = T.parse_snapshot(ANSWER)
        self.assertEqual(
            [
                {"id": "12", "label": "Build", "hex": "#57e389",
                 "color": (0x57, 0xE3, 0x89), "workspace": 0,
                 "focused": False},
                {"id": "31", "label": "31", "hex": "", "color": None,
                 "workspace": 1, "focused": True},
                {"id": "7", "label": "Console", "hex": "", "color": None,
                 "workspace": None, "focused": False},
            ],
            snap["terminals"],
        )
        self.assertEqual(
            ["#62a0ea", "#f66151"], [p["hex"] for p in snap["palette"]]
        )

    def test_a_workspace_that_is_not_an_index_reads_as_none(self):
        for value in (-1, True, "0", 1.0):
            data = {"terminals": [{"id": "1", "workspace": value}]}
            with self.subTest(value=value):
                self.assertIsNone(
                    T.parse_snapshot(data)["terminals"][0]["workspace"])

    def test_no_terminal_is_an_answer(self):
        snap = T.parse_snapshot({"terminals": []})
        self.assertEqual({"palette": [], "terminals": []}, snap)

    def test_what_is_not_an_answer_is_refused(self):
        for data in (
            None, [], {}, {"terminals": {}},
            {"terminals": [{"id": 12, "label": "x"}]},
            {"terminals": [{"id": "x1", "label": "x"}]},
            {"terminals": ["x"]},
        ):
            with self.subTest(data=data):
                self.assertIsNone(T.parse_snapshot(data))


class ReadTest(unittest.TestCase):
    def read(self, reply):
        lines = []
        dbus = FakeDbus(ListTerminals=reply)
        result = T.read_terminals(dbus, lines.append)
        self.assertEqual(
            [("ListTerminals", (), T.CALL_TIMEOUT_SEC)], dbus.calls
        )
        return result, lines

    def test_an_answer_then_reads_the_workspaces(self):
        result, calls = terminals()
        self.assertEqual("ok", result["status"])
        self.assertEqual(
            [("ListTerminals", (), T.CALL_TIMEOUT_SEC),
             ("GetWorkspaces", (), T.CALL_TIMEOUT_SEC)],
            calls,
        )
        self.assertEqual(
            [(BLUE, "R1C1"), (colors.WS_THEME, "R1C2"), (None, "")],
            [(t["ws_color"], t["ws_place"])
             for t in result["snap"]["terminals"]],
        )
        self.assertEqual(T.parse_snapshot(ANSWER)["palette"],
                         result["snap"]["palette"])

    def test_no_terminal_on_a_workspace_reads_no_workspaces(self):
        data = {"terminals": [ANSWER["terminals"][2]]}
        result, calls = terminals(ListTerminals=answer(data))
        self.assertEqual([("ListTerminals", (), T.CALL_TIMEOUT_SEC)], calls)
        self.assertEqual((None, ""), (result["snap"]["terminals"][0][
            "ws_color"], result["snap"]["terminals"][0]["ws_place"]))

    def test_a_failed_workspaces_read_keeps_the_terminals(self):
        stderr = ("GDBus.Error:org.freedesktop.DBus.Error.UnknownMethod: "
                  "No such method “GetWorkspaces”")
        for reply in (Reply(1, "", "Timeout was reached"),
                      Reply(1, "", stderr), Reply(0, "('{}',)")):
            with self.subTest(reply=reply):
                result, _ = terminals(GetWorkspaces=reply)
                self.assertEqual("ok", result["status"])
                self.assertEqual(
                    [dict(t, ws_color=None, ws_place="")
                     for t in T.parse_snapshot(ANSWER)["terminals"]],
                    result["snap"]["terminals"],
                )

    def test_an_extension_before_1_12_gives_no_place(self):
        old = {"active": 0, "workspaces": [
            {k: v for k, v in ws.items() if k != "place"}
            for ws in WORKSPACES["workspaces"]
        ]}
        result, _ = terminals(GetWorkspaces=answer(old))
        self.assertEqual(
            [(BLUE, ""), (colors.WS_THEME, ""), (None, "")],
            [(t["ws_color"], t["ws_place"])
             for t in result["snap"]["terminals"]],
        )

    def test_an_older_extension_lacks_the_method(self):
        stderr = ("GDBus.Error:org.freedesktop.DBus.Error.UnknownMethod: "
                  "No such method “ListTerminals”")
        result, lines = self.read(Reply(1, "", stderr))
        self.assertEqual({"snap": None, "status": "old"}, result)
        self.assertEqual(1, len(lines))

    def test_no_answer_or_an_unreadable_one_is_missing(self):
        for reply in (
            Reply(None, "", "gdbus: not found"),
            Reply(1, "", "Timeout was reached"),
            Reply(0, "('{',)"),
            Reply(0, "('{}',)"),
        ):
            with self.subTest(reply=reply):
                result, _ = self.read(reply)
                self.assertEqual({"snap": None, "status": "missing"}, result)

    def test_each_action_calls_its_method_then_reads_again(self):
        dbus = FakeDbus(
            FocusWindowById=Reply(0, "(true,)"),
            RenameTerminal=Reply(0, "(false,)"),
            SetTerminalColor=Reply(0, "(true,)"),
            ListTerminals=answer(ANSWER),
            GetWorkspaces=answer(WORKSPACES),
        )
        lines = []
        ok, read = T._focus(dbus, lines.append, "12")
        self.assertTrue(ok)
        self.assertEqual("ok", read["status"])
        self.assertFalse(T._rename(dbus, lines.append, "12"))
        ok, _ = T._set_color(dbus, lines.append, "12", "")
        self.assertTrue(ok)
        self.assertEqual(
            [("FocusWindowById", ("12",), T.CALL_TIMEOUT_SEC),
             ("ListTerminals", (), T.CALL_TIMEOUT_SEC),
             ("GetWorkspaces", (), T.CALL_TIMEOUT_SEC),
             ("RenameTerminal", ("12",), T.CALL_TIMEOUT_SEC),
             ("SetTerminalColor", ("12", ""), T.CALL_TIMEOUT_SEC),
             ("ListTerminals", (), T.CALL_TIMEOUT_SEC),
             ("GetWorkspaces", (), T.CALL_TIMEOUT_SEC)],
            dbus.calls,
        )
        self.assertEqual(1, len(lines))  # the refused rename


class FaceTest(unittest.TestCase):
    def test_a_terminal_without_a_colour_takes_the_plain_one(self):
        t = T.parse_snapshot(ANSWER)["terminals"][1]
        face = T.terminal_face(dict(t, focused=False))
        self.assertEqual(colors.shade(colors.TERM_PLAIN, T.SHADE),
                         face.color)
        self.assertEqual("31", face.text)

    def test_the_focused_terminal_is_lighter_and_framed(self):
        t = dict(T.parse_snapshot(ANSWER)["terminals"][0], focused=True)
        face = T.terminal_face(t)
        self.assertEqual(colors.shade(t["color"], T.FOCUSED_SHADE),
                         face.color)
        draw = S.FakeDraw()
        face.extra_draw(draw, 72, 72)
        self.assertEqual(
            [["rectangle", [0, 0, 71, 71],
              {"outline": list(t["color"]), "width": 4}]],
            draw.ops,
        )

    def test_the_background_is_the_workspace_s_colour(self):
        t = terminals()[0]["snap"]["terminals"]
        build = T.terminal_face(t[0])
        self.assertEqual(colors.shade(BLUE, T.SHADE), build.color)
        draw = S.FakeDraw()
        build.extra_draw(draw, 72, 72)  # the band: the terminal's own
        self.assertEqual(list(t[0]["color"]), draw.ops[0][2]["fill"])
        plain = T.terminal_face(t[1])  # a theme-coloured workspace
        self.assertEqual(colors.shade(colors.WS_THEME, T.FOCUSED_SHADE),
                         plain.color)
        draw = S.FakeDraw()
        plain.extra_draw(draw, 72, 72)  # no colour: the frame follows
        self.assertEqual(list(colors.WS_THEME), draw.ops[0][2]["outline"])

    def test_a_window_on_every_workspace_keeps_its_own_colour(self):
        t = terminals()[0]["snap"]["terminals"]
        self.assertEqual(colors.shade(colors.TERM_PLAIN, T.SHADE),
                         T.terminal_face(t[2]).color)
        self.assertEqual("Console", T.terminal_face(t[2]).text)
        coloured = dict(t[2], color=(0xF6, 0x61, 0x51))
        self.assertEqual(colors.shade(coloured["color"], T.SHADE),
                         T.terminal_face(coloured).color)

    def test_the_place_takes_the_first_line(self):
        t = dict(terminals()[0]["snap"]["terminals"][0],
                 label="a very long terminal title")
        lines = T.terminal_face(t).text.split("\n")
        self.assertEqual("R1C1", lines[0])
        self.assertEqual(T.LABEL_LINES, len(lines))
        self.assertTrue(lines[-1].endswith("…"))

    def test_a_frame_contrasts_with_the_colour_it_sits_on(self):
        def ratio(a, b):
            la, lb = sorted((colors.luminance(a), colors.luminance(b)))
            return (lb + 0.05) / (la + 0.05)

        for hex_ in ("#ffffff", "#f8e45c", "#57e389", "#ffa348",
                     "#62a0ea", "#c061cb", "#1c71d8", "#000000"):
            rgb = colors.hex_color(hex_)
            with self.subTest(color=hex_):
                self.assertGreaterEqual(ratio(colors.mark_on(rgb), rgb), 3)
        self.assertEqual(colors.MARK_DARK, colors.mark_on((255, 255, 255)))
        self.assertEqual(colors.ICON_WHITE, colors.mark_on((30, 30, 30)))

    def test_a_long_label_wraps_on_three_lines(self):
        face = T.terminal_face({"label": "a very long terminal title",
                                "color": None, "focused": False})
        self.assertLessEqual(len(face.text.split("\n")), T.LABEL_LINES)

    def test_the_terminal_icon_is_in_the_catalog(self):
        self.assertIn("terminal", icons.ICONS)
        draw = S.FakeDraw()
        icons.ICONS["terminal"](draw, 72, 72)
        self.assertTrue(draw.ops)


class MenuKeysTest(unittest.TestCase):
    def test_a_deck_of_eight_keys_or_more_shows_the_preview(self):
        self.assertEqual(
            {"back": 0, "preview": 1, "rename": 2, "none": 3,
             "slots": [4, 5, 6, 7]},
            T._menu_keys(Geometry(4, 2, 8)),
        )

    def test_a_small_deck_drops_the_preview(self):
        self.assertEqual(
            {"back": 0, "preview": None, "rename": 1, "none": 2,
             "slots": [3, 4, 5]},
            T._menu_keys(Geometry(3, 2, 6)),
        )

    def test_under_five_keys_the_menu_is_too_small(self):
        self.assertIsNone(T._menu_keys(Geometry(2, 2, 4)))
        self.assertIsNone(T._keys(Geometry(1, 1, 1)))


class FrenchTest(unittest.TestCase):
    def test_every_label_of_the_plugin_has_a_french_one(self):
        fr = i18n.LABELS["fr"]
        for label in ("TERM", "TERM\nN/A", "NO\nCOLOR", "NO\nTERMS",
                      "RENAME", "EXT\nOLD", "MORE", "BACK"):
            with self.subTest(label=label):
                self.assertIn(label, fr)


if __name__ == "__main__":
    unittest.main()
