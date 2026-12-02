#!/usr/bin/env python3
# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The Workspaces plugin, and the gdbus command line of a negative
argument.

The home button and the page are pinned by the workspaces__* goldens of
test_erplibre_streamdeck_pages; this file checks what a golden does not
show: how a GetWorkspaces answer is read and refused, how a failed call
is told apart, the faces' colours, and the "--" that lets gdbus take
RenameWorkspace's -1."""

import json
import os
import subprocess
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import streamdeck_stubs as S  # noqa: E402

S.install()
from erplibre_streamdeck import dbus as dbus_mod  # noqa: E402
from erplibre_streamdeck.dbus import Reply  # noqa: E402
from erplibre_streamdeck.plugins import workspaces as W  # noqa: E402
from erplibre_streamdeck.ui import colors  # noqa: E402

ANSWER = {
    "active": 1, "count": 2,
    "workspaces": [
        {"index": 1, "name": "Code", "color": "", "label": "R2 · Code",
         "row": 1, "col": 0, "place": "R2C1"},
        {"index": 0, "name": "Mail", "color": "#62a0ea", "label": "Mail",
         "row": 0, "col": 0},
    ],
    "layout": {"mode": "grid", "fixed": "rows", "rows": 2, "columns": 1,
               "vertical": True},
    "dynamic": True,
}


class FakeDbus:
    """dbus.call's stand-in: answers by method, records the calls."""

    def __init__(self, **replies):
        self.replies = replies
        self.calls = []

    def call(self, method, *args, timeout=3):
        self.calls.append((method, args, timeout))
        return self.replies[method]


class SnapshotTest(unittest.TestCase):
    def test_an_answer_is_read_in_index_order(self):
        snap = W.parse_snapshot(ANSWER)
        self.assertEqual(1, snap["active"])
        self.assertEqual(
            [
                {"index": 0, "name": "Mail", "label": "Mail",
                 "color": (0x62, 0xA0, 0xEA), "place": ""},
                {"index": 1, "name": "Code", "label": "R2 · Code",
                 "color": None, "place": "R2C1"},
            ],
            snap["workspaces"],
        )

    def test_a_missing_label_reads_as_the_name(self):
        data = {"active": 0, "workspaces": [{"index": 0, "name": "Mail"}]}
        self.assertEqual("Mail", W.parse_snapshot(data)["workspaces"][0][
            "label"])

    def test_a_place_that_is_not_text_reads_as_none(self):
        for value in (None, 3, ["R1"]):
            data = {"workspaces": [{"index": 0, "name": "x",
                                    "place": value}]}
            with self.subTest(value=value):
                self.assertEqual(
                    "", W.parse_snapshot(data)["workspaces"][0]["place"])

    def test_what_is_not_an_answer_is_refused(self):
        for data in (
            None, [], {}, {"workspaces": []},
            {"workspaces": [{"index": "0", "name": "x"}]},
            {"workspaces": [{"index": -1, "name": "x"}]},
            {"workspaces": [{"index": True, "name": "x"}]},
            {"workspaces": [{"index": 0}]},
            {"workspaces": ["x"]},
        ):
            with self.subTest(data=data):
                self.assertIsNone(W.parse_snapshot(data))

    def test_an_active_index_that_is_not_one_marks_none(self):
        data = dict(ANSWER, active="1")
        snap = W.parse_snapshot(data)
        self.assertEqual(-1, snap["active"])
        self.assertIsNone(W._active(snap))

    def test_colours(self):
        self.assertEqual((255, 163, 72), colors.hex_color("#ffa348"))
        for value in ("", "none", "#fff", "#gggggg", None, 7):
            self.assertIsNone(colors.hex_color(value))
        self.assertEqual((40, 0, 100), colors.shade((80, 1, 200), 0.5))


class ReadTest(unittest.TestCase):
    def read(self, reply):
        lines = []
        dbus = FakeDbus(GetWorkspaces=reply)
        result = W.read_workspaces(dbus, lines.append)
        self.assertEqual(
            [("GetWorkspaces", (), W.CALL_TIMEOUT_SEC)], dbus.calls
        )
        return result, lines

    def test_an_answer(self):
        result, lines = self.read(
            Reply(0, S.gvariant_string(json.dumps(ANSWER)).strip())
        )
        self.assertEqual("ok", result["status"])
        self.assertEqual(W.parse_snapshot(ANSWER), result["snap"])
        self.assertEqual([], lines)

    def test_an_older_extension_lacks_the_method(self):
        stderr = ("GDBus.Error:org.freedesktop.DBus.Error.UnknownMethod: "
                  "No such method “GetWorkspaces”")
        result, lines = self.read(Reply(1, "", stderr))
        self.assertEqual({"snap": None, "status": "old"}, result)
        self.assertEqual([f"GetWorkspaces dbus: {stderr}"], lines)

    def test_the_lacking_method_is_read_in_the_shell_s_locale(self):
        # The Shell writes the message in its own locale: only the error
        # name and the method it quotes are the same in every language.
        stderr = ("GDBus.Error:org.freedesktop.DBus.Error.UnknownMethod: "
                  "La méthode « GetWorkspaces » n’existe pas")
        result, _ = self.read(Reply(1, "", stderr))
        self.assertEqual("old", result["status"])

    def test_the_object_gone_is_missing_in_any_locale(self):
        for message in (
            "Object does not exist at path “/org/example/Demo”",
            "L’objet n’existe pas à l’emplacement « /org/example/Demo »",
            "L’interface « org.example.Demo » n’existe pas pour l’objet",
        ):
            with self.subTest(message=message):
                stderr = ("GDBus.Error:org.freedesktop.DBus.Error."
                          f"UnknownMethod: {message}")
                result, _ = self.read(Reply(1, "", stderr))
                self.assertEqual("missing", result["status"])

    def test_no_answer_or_an_unreadable_one_is_missing(self):
        for reply in (
            Reply(None, "", "gdbus: not found"),
            Reply(1, "", "Timeout was reached"),
            Reply(0, "('{',)"),
            Reply(0, "('{}',)"),
            Reply(0, "(true,)"),
        ):
            with self.subTest(reply=reply):
                result, lines = self.read(reply)
                self.assertEqual({"snap": None, "status": "missing"}, result)
                self.assertEqual(1, len(lines))

    def test_the_rename_and_the_switch_call_their_methods(self):
        dbus = FakeDbus(
            RenameWorkspace=Reply(0, "(true,)"),
            ActivateWorkspace=Reply(0, "(false,)"),
            GetWorkspaces=Reply(1, "", "Timeout was reached"),
        )
        lines = []
        self.assertTrue(W._rename(dbus, lines.append))
        ok, read = W._activate(dbus, lines.append, 3)
        self.assertFalse(ok)
        self.assertEqual("missing", read["status"])
        self.assertEqual(
            [("RenameWorkspace", (-1,), W.CALL_TIMEOUT_SEC),
             ("ActivateWorkspace", (3,), W.CALL_TIMEOUT_SEC),
             ("GetWorkspaces", (), W.CALL_TIMEOUT_SEC)],
            dbus.calls,
        )


class FaceTest(unittest.TestCase):
    def test_a_workspace_without_a_colour_takes_the_theme_stand_in(self):
        ws = W.parse_snapshot(ANSWER)["workspaces"][1]
        face = W.workspace_face(ws, False)
        self.assertEqual(W.shade(colors.WS_THEME, W.SHADE), face.color)
        self.assertIsNone(face.extra_draw)
        self.assertEqual("R2 · Code", face.text)

    def test_the_active_workspace_is_lighter_and_framed(self):
        ws = W.parse_snapshot(ANSWER)["workspaces"][0]
        face = W.workspace_face(ws, True)
        self.assertEqual(W.shade(ws["color"], W.ACTIVE_SHADE), face.color)
        draw = S.FakeDraw()
        face.extra_draw(draw, 72, 72)
        self.assertEqual(
            [["rectangle", [0, 0, 71, 71],
              {"outline": list(ws["color"]), "width": 4}]],
            draw.ops,
        )

    def test_each_key_shows_its_own_prefixed_label_not_the_name(self):
        snap = W.parse_snapshot(ANSWER)
        self.assertEqual(
            ["Mail", "R2 · Code"],
            [W.workspace_face(ws, ws["index"] == snap["active"]).text
             for ws in snap["workspaces"]],
        )

    def test_a_long_label_is_cut_to_three_lines(self):
        ws = {"index": 0, "name": "x", "color": None,
              "label": "A very long workspace name indeed"}
        text = W.workspace_face(ws, False).text
        lines = text.split("\n")
        self.assertEqual(W.LABEL_LINES, len(lines))
        self.assertTrue(all(len(line) <= W.LABEL_CHARS for line in lines))
        self.assertTrue(text.endswith("…"))


class FakeCtx:
    """The part of a Context the faces and the page read."""

    def __init__(self, snap, dbus_ok):
        self.dbus_ok = dbus_ok
        self._state = types.SimpleNamespace(
            snap=snap, status="ok", offset=0
        )
        self.geo = types.SimpleNamespace(total_keys=15)
        self.keys = W._keys(self.geo)
        self.faces = {}

    def state(self):
        return self._state

    def t(self, text):
        return text

    def set_key(self, key, face):
        self.faces[key] = face


class InterfaceGoneTest(unittest.TestCase):
    """The poll stops while the extension's interface is missing and
    leaves the last snapshot in place: the faces must not show it."""

    def test_the_home_button_does_not_show_a_stale_workspace(self):
        snap = W.parse_snapshot(ANSWER)
        self.assertEqual("R2 · Code", W._home_face(FakeCtx(snap, True)).text)
        face = W._home_face(FakeCtx(snap, False))
        self.assertEqual("WKSP\nN/A", face.text)
        self.assertEqual(colors.WS_NA, face.color)

    def test_an_older_extension_gone_reads_unavailable(self):
        ctx = FakeCtx(None, False)
        ctx.state().status = "old"
        self.assertEqual("WKSP\nN/A", W._home_face(ctx).text)

    def test_the_page_lists_no_stale_workspace(self):
        ctx = FakeCtx(W.parse_snapshot(ANSWER), False)
        W._render(ctx)
        self.assertEqual(colors.WS_NA, ctx.faces[1].color)
        self.assertEqual("WKSP\nN/A", ctx.faces[2].text)
        self.assertEqual(
            {""}, {ctx.faces[k].text for k in range(3, 15)}
        )

    def test_rename_does_not_call_without_the_interface(self):
        ctx = FakeCtx(W.parse_snapshot(ANSWER), False)
        ctx.run_blocking = mock.Mock()
        ctx.dbus, ctx.log = None, None
        W._handle(ctx, 1)
        ctx.run_blocking.assert_not_called()


class LacksTest(unittest.TestCase):
    """Reply.lacks: a missing method, told apart in any locale."""

    NAME = "GDBus.Error:org.freedesktop.DBus.Error.UnknownMethod: "

    def test_a_missing_method_in_english_or_french(self):
        for message in ("No such method “Probe”",
                        "La méthode « Probe » n’existe pas"):
            with self.subTest(message=message):
                self.assertTrue(Reply(1, "", self.NAME + message)
                                .lacks("Probe"))

    def test_another_method_an_object_or_a_success_is_not(self):
        self.assertFalse(Reply(1, "", self.NAME + "No such method “ProbeX”")
                         .lacks("Probe"))
        self.assertFalse(Reply(1, "", self.NAME + "L’objet n’existe pas")
                         .lacks("Probe"))
        self.assertFalse(Reply(1, "", "Error: Timeout was reached Probe")
                         .lacks("Probe"))
        self.assertFalse(Reply(0, "(true,)", "").lacks("Probe"))


class NegativeArgumentTest(unittest.TestCase):
    """gdbus parses its own options before the method's arguments: a
    bare -1 is refused as an unknown option, -- ends the options."""

    def argv(self, *args):
        seen = []

        def run(argv, **kwargs):
            seen.append(argv)
            return subprocess.CompletedProcess(argv, 0, "(true,)\n", "")

        with mock.patch("subprocess.run", run):
            dbus_mod.call("RenameWorkspace", *args)
        return seen[0]

    def test_a_negative_argument_follows_a_double_dash(self):
        argv = self.argv(-1)
        self.assertEqual(["--", "-1"], argv[-2:])
        self.assertIn("--method", argv[: argv.index("--")])

    def test_other_arguments_keep_the_command_line_unchanged(self):
        self.assertNotIn("--", self.argv(2))
        self.assertNotIn("--", self.argv("-x"))
        self.assertEqual("'-x'", self.argv("-x")[-1])


if __name__ == "__main__":
    unittest.main()
