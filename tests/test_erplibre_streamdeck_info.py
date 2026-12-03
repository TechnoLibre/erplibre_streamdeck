#!/usr/bin/env python3
# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The Info plugin.

The page itself is pinned by the info__* goldens of
test_erplibre_streamdeck_pages; this file checks what a golden does not
show: the parsing of `gnome-extensions info`, of `gnome-extensions list
--details` and of a CONTRACT.md, the commit read from a clone's .git,
the face of each item for a sound, a mismatched and an absent source,
the paging, the PROBLEMS and SHELL EXT presses, the extensions page and
the page of one extension: the gnome-extensions commands it runs, under
a stubbed subprocess.run, and the confirmation before ERPLibre Home is
disabled. Every value is invented."""

import json
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import streamdeck_stubs as S  # noqa: E402

S.install()
from erplibre_streamdeck import dbus as dbus_mod  # noqa: E402
from erplibre_streamdeck.plugin import Geometry  # noqa: E402
from erplibre_streamdeck.plugins import info as I  # noqa: E402
from erplibre_streamdeck.ui import colors, i18n, icons, problems  # noqa: E402

DECK_DIR = Path(__file__).resolve().parents[1]
SHA = "0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c"
OTHER_SHA = "1234567890abcdef1234567890abcdef12345678"
INFO_TEXT = (
    "demo@example.org\n"
    "  Name: Demo\n"
    "  Description: A demo: with a colon\n"
    "  Path: /srv/demo/extension\n"
    "  Version: 4\n"
    "  Enabled: Yes\n"
    "  State: ACTIVE\n"
)

LIST_TEXT = (
    "zeta@demo.invalid\n"
    "  Name: Zeta Panel\n"
    "  Description: Moves: the panel\n"
    "  Path: /srv/demo/zeta\n"
    "  URL: https://demo.invalid/zeta\n"
    "  Version: 12\n"
    "  Enabled: No\n"
    "  State: INACTIVE\n"
    "\n"
    "alpha@demo.invalid\n"
    "  Name: alpha clock\n"
    "  Enabled: Yes\n"
    "  State: ACTIVE\n"
    "\n"
    "bare@demo.invalid\n"
)


def _ext(uuid, name, enabled, state):
    return {"uuid": uuid, "name": name, "description": None, "path": None,
            "url": None, "version": None, "enabled": enabled,
            "state": state}


EXTENSIONS = [
    _ext("one@demo.invalid", "Demo One", True, "ACTIVE"),
    _ext("two@demo.invalid", "Demo Two", True, "ACTIVE"),
    _ext("three@demo.invalid", "Demo Three", False, "INACTIVE"),
]


def _snapshot(*severities):
    return {
        "open": {
            f"p{i}": {"severity": sev, "group": "demo"}
            for i, sev in enumerate(severities)
        },
        "history": [], "probed": {}, "revision": len(severities),
    }


class FakeCtx:
    """The parts of a Context the plugin's faces and handle use."""

    def __init__(self, geo=Geometry(5, 3, 15), dbus_ok=True, snapshot=None,
                 pages=("info", "surveillance")):
        self.geo = geo
        self.dbus_ok = dbus_ok
        self.page = "info"
        self.keys = I._keys(geo)
        self._snapshot = snapshot or _snapshot()
        self._pages = set(pages)
        self._states = {}
        self.painted = {}
        self.went = []
        self.renders = 0

    def t(self, label):
        return i18n.t(label)

    def state(self, plugin_id=None):
        return self._states.setdefault(
            plugin_id or "info", types.SimpleNamespace()
        )

    def alerts(self):
        return self._snapshot

    def has_page(self, page_id):
        return page_id in self._pages

    def goto(self, page_id):
        self.went.append(page_id)
        self.page = page_id

    def home(self):
        self.went.append("idle")
        self.page = "idle"

    def render(self):
        self.renders += 1
        if self.page == I.EXTENSIONS_PAGE:
            I._render_extensions(self)
        elif self.page == I.EXTENSION_PAGE:
            I._render_extension(self)
        else:
            I._render(self)

    def set_key(self, key, face):
        self.painted[key] = face


def _data(**over):
    data = {
        "deck": {"contract": "9.9", "commit": "0f1e2d3", "started":
                 "0f1e2d3", "hot": True},
        "ext": {"status": "found", "state": "ACTIVE", "version": "4",
                "contract": dbus_mod.EXTENSION_CONTRACT},
        "extensions": [dict(ext) for ext in EXTENSIONS],
        "erplibre": {"erplibre": "0.42.0", "odoo": "17.0"},
        "shell": "47.3",
        "system": {"kernel": "6.1.0-99-demo", "session": "wayland",
                   "uptime": 3725.0, "load": [0.5, 0.4, 0.3], "cpus": 4},
    }
    for key, value in over.items():
        data[key] = dict(data[key], **value) if isinstance(
            data[key], dict
        ) else value
    return data


# ---------------------------------------------------------------- parsing


class ExtensionInfoTest(unittest.TestCase):
    def test_the_fields_are_read(self):
        self.assertEqual(
            {"state": "ACTIVE", "version": "4",
             "path": "/srv/demo/extension", "enabled": True},
            I.parse_extension_info(INFO_TEXT),
        )

    def test_missing_fields_are_none(self):
        self.assertEqual(
            {"state": None, "version": None, "path": None,
             "enabled": None},
            I.parse_extension_info("demo@example.org\n"),
        )
        self.assertEqual(
            "OUT OF DATE",
            I.parse_extension_info("x\n  State: OUT OF DATE\n")["state"],
        )

    def _read(self, which=True, run=None):
        logged = []
        with mock.patch.object(
            I.shutil, "which", lambda name: "/usr/bin/x" if which else None
        ), mock.patch.object(I.subprocess, "run", run):
            return I.read_extension(logged.append), logged

    def test_a_found_extension_reads_the_contract_of_its_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "CONTRACT.md").write_text(
                "# C\n\n**Contract version: 2.5**\n", encoding="utf-8"
            )
            text = INFO_TEXT.replace("/srv/demo/extension", tmp)
            seen = {}

            def run(argv, **kw):
                seen.update(argv=argv, **kw)
                return subprocess.CompletedProcess(argv, 0, text, "")

            out, logged = self._read(run=run)
        self.assertEqual(
            {"status": "found", "state": "ACTIVE", "version": "4",
             "contract": "2.5"},
            out,
        )
        self.assertEqual([], logged)
        self.assertEqual(
            ["gnome-extensions", "info", dbus_mod.EXTENSION_UUID],
            seen["argv"],
        )
        self.assertEqual("C.UTF-8", seen["env"]["LC_ALL"])
        self.assertEqual(I.COMMAND_TIMEOUT_SEC, seen["timeout"])

    def test_an_extension_without_contract_file_has_none(self):
        def run(argv, **kw):
            return subprocess.CompletedProcess(argv, 0, INFO_TEXT, "")

        with mock.patch.object(Path, "read_text", side_effect=OSError):
            out, _ = self._read(run=run)
        self.assertEqual(("found", None), (out["status"], out["contract"]))

    def test_an_unknown_uuid_is_absent(self):
        def run(argv, **kw):
            return subprocess.CompletedProcess(
                argv, 2, "Extension “x” doesn't exist\n", ""
            )

        out, logged = self._read(run=run)
        self.assertEqual("absent", out["status"])
        self.assertEqual([], logged)

    def test_a_failure_or_no_tool_is_unknown_and_logged(self):
        def run(argv, **kw):
            return subprocess.CompletedProcess(argv, 1, "", "no shell\n")

        out, logged = self._read(run=run)
        self.assertEqual("unknown", out["status"])
        self.assertIn("no shell", logged[0])

        def timeout(argv, **kw):
            raise subprocess.TimeoutExpired(argv, 5)

        out, logged = self._read(run=timeout)
        self.assertEqual("unknown", out["status"])
        self.assertEqual(1, len(logged))
        out, logged = self._read(which=False, run=None)
        self.assertEqual("unknown", out["status"])
        self.assertEqual(["gnome-extensions not found"], logged)


class ExtensionListTest(unittest.TestCase):
    def test_every_block_is_read_in_order(self):
        out = I.parse_extension_list(LIST_TEXT)
        self.assertEqual(
            ["zeta@demo.invalid", "alpha@demo.invalid", "bare@demo.invalid"],
            [e["uuid"] for e in out],
        )
        self.assertEqual(
            {"uuid": "zeta@demo.invalid", "name": "Zeta Panel",
             "description": "Moves: the panel", "path": "/srv/demo/zeta",
             "url": "https://demo.invalid/zeta", "version": "12",
             "enabled": False, "state": "INACTIVE"},
            out[0],
        )
        self.assertEqual((True, "ACTIVE"),
                         (out[1]["enabled"], out[1]["state"]))

    def test_missing_fields_are_none_and_the_name_is_the_uuid(self):
        bare = I.parse_extension_list(LIST_TEXT)[2]
        self.assertEqual(
            {"uuid": "bare@demo.invalid", "name": "bare@demo.invalid",
             "description": None, "path": None, "url": None,
             "version": None, "enabled": None, "state": None},
            bare,
        )
        lower = I.parse_extension_list(
            "x@demo.invalid\n  State: out of date\n"
        )
        self.assertEqual("OUT OF DATE", lower[0]["state"])

    def test_garbage_is_skipped(self):
        text = (
            "  Name: before any entry\n"
            "Some warning: not an entry\n"
            "  Name: still outside\n"
            "ok@demo.invalid\n"
            "  no key here\n"
            "  Unknown: field\n"
            "  Name:\n"
            "  Name: Kept\n"
            "  Name: Second ignored\n"
            "two words\n"
            "  State: ACTIVE\n"
        )
        out = I.parse_extension_list(text)
        self.assertEqual(1, len(out))
        self.assertEqual(("ok@demo.invalid", "Kept", "ACTIVE"),
                         (out[0]["uuid"], out[0]["name"], out[0]["state"]))

    def test_a_multi_line_description_stays_in_its_entry(self):
        text = (
            "first@demo.invalid\n"
            "  Name: First\n"
            "  Description: Line one\n"
            "Enjoy!\n"
            "A second line at column zero\n"
            "  Indented: text of the description\n"
            "\n"
            "After an empty line\n"
            "\n"
            "Enjoy!\n"
            "  Path: /srv/demo/first\n"
            "  Enabled: Yes\n"
            "  State: ACTIVE\n"
            "\n"
            "second@demo.invalid\n"
            "  Name: Second\n"
            "  Description: Short\n"
            "  Enabled: No\n"
            "  State: OUT OF DATE\n"
        )
        out = I.parse_extension_list(text)
        self.assertEqual(["first@demo.invalid", "second@demo.invalid"],
                         [e["uuid"] for e in out])
        self.assertEqual(
            {"uuid": "first@demo.invalid", "name": "First",
             "description": "Line one\nEnjoy!\nA second line at column "
                            "zero\nIndented: text of the description\n"
                            "After an empty line\nEnjoy!",
             "path": "/srv/demo/first", "url": None, "version": None,
             "enabled": True, "state": "ACTIVE"},
            out[0],
        )
        self.assertEqual((False, "OUT OF DATE"),
                         (out[1]["enabled"], out[1]["state"]))

    def test_no_extensions(self):
        self.assertEqual([], I.parse_extension_list(""))
        self.assertEqual([], I.parse_extension_list(None))
        self.assertEqual([], I.parse_extension_list("\n\n"))

    def test_enabled_first_then_by_name(self):
        exts = [
            _ext("d@demo.invalid", "delta", False, "INACTIVE"),
            _ext("b@demo.invalid", "Bravo", True, "ERROR"),
            _ext("c@demo.invalid", "charlie", None, None),
            _ext("a2@demo.invalid", "Alpha", True, "ACTIVE"),
            _ext("a1@demo.invalid", "alpha", True, "ACTIVE"),
        ]
        self.assertEqual(
            ["a1@demo.invalid", "a2@demo.invalid", "b@demo.invalid",
             "c@demo.invalid", "d@demo.invalid"],
            [e["uuid"] for e in I.sort_extensions(exts)],
        )

    def _read(self, which=True, run=None):
        logged = []
        with mock.patch.object(
            I.shutil, "which", lambda name: "/usr/bin/x" if which else None
        ), mock.patch.object(I.subprocess, "run", run):
            return I.read_extensions(logged.append), logged

    def test_the_command_is_run_and_sorted(self):
        seen = {}

        def run(argv, **kw):
            seen.update(argv=argv, **kw)
            return subprocess.CompletedProcess(argv, 0, LIST_TEXT, "")

        out, logged = self._read(run=run)
        self.assertEqual(
            ["alpha@demo.invalid", "bare@demo.invalid", "zeta@demo.invalid"],
            [e["uuid"] for e in out],
        )
        self.assertEqual([], logged)
        self.assertEqual(["gnome-extensions", "list", "--details"],
                         seen["argv"])
        self.assertEqual("C.UTF-8", seen["env"]["LC_ALL"])
        self.assertEqual(I.COMMAND_TIMEOUT_SEC, seen["timeout"])

    def test_a_failure_is_none_and_logged_no_tool_is_none(self):
        def run(argv, **kw):
            return subprocess.CompletedProcess(argv, 1, "", "no shell\n")

        out, logged = self._read(run=run)
        self.assertIsNone(out)
        self.assertIn("no shell", logged[0])

        def timeout(argv, **kw):
            raise subprocess.TimeoutExpired(argv, 5)

        out, logged = self._read(run=timeout)
        self.assertEqual((None, 1), (out, len(logged)))
        out, logged = self._read(which=False, run=None)
        self.assertEqual((None, []), (out, logged))

    def test_the_poll_reads_the_list_and_logs_once(self):
        """A missing tool is written once for the pass, by the read of
        the ERPLibre Home extension; a list that keeps failing is
        written once while it repeats."""
        I._RT.reset()
        self.addCleanup(I._RT.reset)
        logged = []

        def run(argv, **kw):
            if argv[:2] == ["gnome-extensions", "list"]:
                return subprocess.CompletedProcess(argv, 1, "", "boom\n")
            if argv[0] == "gnome-shell":
                return subprocess.CompletedProcess(
                    argv, 0, "GNOME Shell 99.1\n", ""
                )
            return subprocess.CompletedProcess(argv, 0, INFO_TEXT, "")

        with mock.patch.object(I.shutil, "which", lambda n: "/x"), \
                mock.patch.object(I.subprocess, "run", run), \
                mock.patch.object(I._RT, "log",
                                  I.RepeatLog(logged.append, "Info")):
            self.assertIsNone(I._read()["extensions"])
            self.assertIsNone(I._read()["extensions"])
        self.assertEqual(["gnome-extensions list exit 1: boom"], logged)
        logged.clear()
        with mock.patch.object(I.shutil, "which", lambda n: None), \
                mock.patch.object(I._RT, "log",
                                  I.RepeatLog(logged.append, "Info")):
            self.assertIsNone(I._read()["extensions"])
        self.assertEqual(["gnome-extensions not found"], logged)


class ShellVersionTest(unittest.TestCase):
    def test_the_last_word_is_the_version(self):
        def run(argv, **kw):
            return subprocess.CompletedProcess(
                argv, 0, "GNOME Shell 47.rc\n", ""
            )

        with mock.patch.object(I.shutil, "which", lambda n: "/x"), \
                mock.patch.object(I.subprocess, "run", run):
            self.assertEqual("47.rc", I.read_shell_version([].append))

    def test_no_tool_is_none(self):
        with mock.patch.object(I.shutil, "which", lambda n: None):
            self.assertIsNone(I.read_shell_version([].append))


class ShellRetryTest(unittest.TestCase):
    """GNOME Shell's version is kept once read, and read again while a
    read fails, so N/A clears when the Shell answers and the journal
    says "recovered" only after a read that worked."""

    def setUp(self):
        I._RT.reset()
        self.addCleanup(I._RT.reset)

    def test_a_failed_read_is_tried_again_then_kept(self):
        answers = ["", "GNOME Shell 99.1\n"]
        runs = []

        def run(argv, **kw):
            if argv[0] == "gnome-shell":
                runs.append(argv)
                return subprocess.CompletedProcess(
                    argv, 0, answers.pop(0) if answers else "", ""
                )
            return subprocess.CompletedProcess(argv, 0, INFO_TEXT, "")

        logged = []
        with mock.patch.object(I.shutil, "which", lambda n: "/x"), \
                mock.patch.object(I.subprocess, "run", run), \
                mock.patch.object(I, "_log", logged.append), \
                mock.patch.object(I._RT, "log",
                                  I.RepeatLog(logged.append, "Info")):
            self.assertIsNone(I._read()["shell"])
            self.assertEqual("99.1", I._read()["shell"])
            self.assertEqual("99.1", I._read()["shell"])
        self.assertEqual(2, len(runs))
        self.assertEqual("Info: recovered", logged[-1])
        self.assertEqual(2, len(logged))


class ContractTest(unittest.TestCase):
    def test_the_version_line_is_read(self):
        text = "# Contract\n\n**Contract version: 1.12**\n\nbody\n"
        self.assertEqual("1.12", I.parse_contract_version(text))

    def test_none_or_two_lines_give_none(self):
        self.assertIsNone(I.parse_contract_version("no version here"))
        self.assertIsNone(I.parse_contract_version(
            "**Contract version: 1.1**\n**Contract version: 1.2**\n"
        ))
        self.assertIsNone(I.parse_contract_version(
            "  **Contract version: 1.1**\n"
        ))
        self.assertIsNone(I.parse_contract_version(None))

    def test_a_mismatch_is_another_major_or_an_older_minor(self):
        self.assertFalse(I.contract_mismatch("1.7", "1.7"))
        self.assertFalse(I.contract_mismatch("1.8", "1.7"))
        self.assertFalse(I.contract_mismatch("1.10", "1.7"))
        self.assertTrue(I.contract_mismatch("1.6", "1.7"))
        self.assertTrue(I.contract_mismatch("2.0", "1.7"))
        self.assertFalse(I.contract_mismatch(None, "1.7"))
        self.assertFalse(I.contract_mismatch("x", "1.7"))

    def test_the_deck_contract_names_the_extension_contract(self):
        """CONTRACT.md's newest "the extension's contract X.Y" is the
        one dbus.EXTENSION_CONTRACT states."""
        text = (DECK_DIR / "CONTRACT.md").read_text(encoding="utf-8")
        named = re.findall(r"extension's\s+contract\s+(\d+\.\d+)", text)
        newest = max(named, key=I.version_tuple)
        self.assertEqual(dbus_mod.EXTENSION_CONTRACT, newest)


class GitTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _git(self, head, files=()):
        git = self.repo / ".git"
        git.mkdir()
        (git / "HEAD").write_text(head, encoding="utf-8")
        for name, text in files:
            path = git / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return git

    def test_a_loose_ref(self):
        self._git("ref: refs/heads/main\n",
                  [("refs/heads/main", SHA + "\n")])
        self.assertEqual(SHA[:7], I.short_commit(self.repo))

    def test_a_packed_ref(self):
        self._git("ref: refs/heads/dev\n", [("packed-refs", (
            "# pack-refs with: peeled fully-peeled sorted\n"
            f"{OTHER_SHA} refs/heads/main\n"
            f"{SHA} refs/heads/dev\n"
            f"^{OTHER_SHA}\n"
        ))])
        self.assertEqual(SHA[:7], I.short_commit(self.repo))

    def test_a_detached_head(self):
        self._git(SHA + "\n")
        self.assertEqual(SHA[:10], I.short_commit(self.repo, 10))

    def test_a_git_file_and_a_common_dir(self):
        main = self.repo / "main.git"
        (main / "refs" / "heads").mkdir(parents=True)
        (main / "refs" / "heads" / "topic").write_text(SHA + "\n")
        wt = main / "worktrees" / "wt"
        wt.mkdir(parents=True)
        (wt / "HEAD").write_text("ref: refs/heads/topic\n")
        (wt / "commondir").write_text("../..\n")
        clone = self.repo / "clone"
        clone.mkdir()
        (clone / ".git").write_text(f"gitdir: {wt}\n")
        self.assertEqual(SHA[:7], I.short_commit(clone))

    def test_missing_or_bad_gives_none(self):
        self.assertIsNone(I.short_commit(self.repo))
        self._git("ref: refs/heads/none\n")
        self.assertIsNone(I.short_commit(self.repo))
        (self.repo / ".git" / "HEAD").write_text("not a commit\n")
        self.assertIsNone(I.short_commit(self.repo))


class LocalReadsTest(unittest.TestCase):
    def test_erplibre_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual({"erplibre": None, "odoo": None},
                             I.read_erplibre(root))
            (root / ".erplibre-semver-version").write_text("0.42.0")
            (root / ".erplibre-version").write_text(
                "odoo16.0_python3.10.99\n"
            )
            self.assertEqual({"erplibre": "0.42.0", "odoo": "16.0"},
                             I.read_erplibre(root))
            (root / ".odoo-version").write_text("17.0\n")
            self.assertEqual("17.0", I.read_erplibre(root)["odoo"])

    def test_system_reads_its_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            (proc / "uptime").write_text("90061.5 1.0\n")
            (proc / "loadavg").write_text("1.50 1.00 0.50 2/99 77\n")
            uname = os.uname_result(("Linux", "n", "6.1.0-1-demo", "", ""))
            with mock.patch.multiple(
                I, PROC_DIR=proc, ENVIRON={"XDG_SESSION_TYPE": "x11"},
                UNAME=lambda: uname, CPU_COUNT=lambda: 2,
            ):
                out = I.read_system([].append)
        self.assertEqual(
            {"kernel": "6.1.0-1-demo", "session": "x11",
             "uptime": 90061.5, "load": [1.5, 1.0, 0.5], "cpus": 2},
            out,
        )

    def test_unreadable_proc_files_are_logged(self):
        logged = []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.multiple(
            I, PROC_DIR=Path(tmp), ENVIRON={}, CPU_COUNT=lambda: None,
        ):
            out = I.read_system(logged.append)
        self.assertEqual((None, None, None, None), (
            out["session"], out["uptime"], out["load"], out["cpus"]
        ))
        self.assertEqual(2, len(logged))

    def test_the_hot_marker_follows_the_watcher_setting(self):
        with mock.patch.object(I, "ENVIRON", {}):
            self.assertTrue(I.read_deck()["hot"])
        env = {"ERPLIBRE_STREAMDECK_HOT_RELOAD": "off"}
        with mock.patch.object(I, "ENVIRON", env):
            self.assertFalse(I.read_deck()["hot"])


# ------------------------------------------------------------------ faces


class FacesTest(unittest.TestCase):
    def face(self, item, data, **ctx):
        return I.item_face(FakeCtx(**ctx), item, data)

    def test_extension_states(self):
        cases = (
            (True, "ACTIVE", "ON", "ok"),
            (True, "ENABLED", "ON", "ok"),
            (False, "INACTIVE", "OFF", "off"),
            (False, "DISABLED", "OFF", "off"),
            (None, "INITIALIZED", "OFF", "off"),
            (True, "INACTIVE", "OFF", "degraded"),
            (True, "ACTIVATING", "STARTING", "degraded"),
            (True, "ENABLING", "STARTING", "degraded"),
            (True, "DEACTIVATING", "STOPPING", "degraded"),
            (False, "DOWNLOADING", "LOADING", "degraded"),
            (False, "UNINSTALLED", "REMOVED", "degraded"),
            (False, "UNKNOWN", "UNKNOWN", "degraded"),
            (True, "SOMETHINGNEW", "SOMETHI…", "degraded"),
            (True, "ERROR", "ERROR", "broken"),
            (True, "OUT OF DATE", "OUTDATED", "broken"),
            (None, "OUT OF DATE", "OUTDATED", "broken"),
            # Turned off, GNOME still reports these: they read as off.
            (False, "OUT OF DATE", "OUTDATED", "off"),
            (False, "ERROR", "ERROR", "off"),
            (True, None, "?", "unknown"),
        )
        for enabled, state, word, want in cases:
            ext = _ext("x@demo.invalid", "X", enabled, state)
            self.assertEqual((word, want), I.extension_state(ext), state)
        self.assertEqual(colors.INFO_EXT_OFF, I.extension_color("off"))
        self.assertEqual(problems.state_color("ok"),
                         I.extension_color("ok"))

    def test_shell_ext_counts_and_colour(self):
        face = self.face("extensions", _data())
        self.assertEqual(("SHELL EXT\n2 ON\n1 OFF",
                          problems.state_color("ok")),
                         (face.text, face.color))
        late = _data(extensions=EXTENSIONS + [
            _ext("l@demo.invalid", "Late", True, "ACTIVATING")
        ])
        face = self.face("extensions", late)
        self.assertEqual(("SHELL EXT\n2 ON\n2 OFF",
                          problems.state_color("degraded")),
                         (face.text, face.color))
        bad = _data(extensions=EXTENSIONS + [
            _ext("e@demo.invalid", "Err", True, "ERROR"),
            _ext("o@demo.invalid", "Old", True, "OUT OF DATE"),
            _ext("d@demo.invalid", "Dormant", False, "OUT OF DATE"),
        ])
        face = self.face("extensions", bad)
        self.assertEqual(("SHELL EXT\n2 ON\n2 ERROR",
                          problems.state_color("broken")),
                         (face.text, face.color))
        none = self.face("extensions", _data(extensions=[]))
        self.assertEqual("SHELL EXT\n0 ON\n0 OFF", none.text)
        na = self.face("extensions", _data(extensions=None))
        self.assertEqual(("SHELL EXT\nN/A", colors.INFO_NA),
                         (na.text, na.color))

    def test_shell_ext_in_french(self):
        bad = _data(extensions=EXTENSIONS * 33 + [
            _ext("e@demo.invalid", "Err", True, "ERROR"),
        ])
        with mock.patch.object(i18n, "LANG", "fr"):
            self.assertEqual("EXT SHELL\n2 ACTIVE\n1 INACT",
                             self.face("extensions", _data()).text)
            self.assertEqual("EXT SHELL\n66 ACTIVE\n1 ERREUR",
                             self.face("extensions", bad).text)
            on = _data(extensions=EXTENSIONS * 33)
            self.assertEqual("EXT SHELL\n66 ACTIVE\n33 INACT",
                             self.face("extensions", on).text)

    def test_an_extension_key(self):
        ctx = FakeCtx()
        face = I.extension_face(ctx, _ext("x@demo.invalid", "Demo One",
                                          True, "ACTIVE"))
        self.assertEqual(("Demo One\nON", problems.state_color("ok")),
                         (face.text, face.color))
        long = _ext("x@demo.invalid", "Extraordinarily Long Demo Name",
                    False, "INACTIVE")
        face = I.extension_face(ctx, long)
        lines = face.text.split("\n")
        self.assertEqual(3, len(lines))
        self.assertEqual("OFF", lines[2])
        self.assertTrue(lines[1].endswith("…"), lines)
        self.assertEqual(colors.INFO_EXT_OFF, face.color)
        for line in lines:
            self.assertLessEqual(len(line), I.LINE_CHARS, line)
        face = I.extension_face(ctx, _ext("x@demo.invalid", "Broken",
                                          True, "OUT OF DATE"))
        self.assertEqual(("Broken\nOUTDATED",
                          problems.state_color("broken")),
                         (face.text, face.color))
        with mock.patch.object(i18n, "LANG", "fr"):
            face = I.extension_face(ctx, _ext("x@demo.invalid", "Demo",
                                              True, "ERROR"))
            self.assertEqual("Demo\nERREUR", face.text)

    def test_before_the_first_read_items_wait(self):
        for item in I.ITEMS[:-1]:
            face = self.face(item, None)
            self.assertEqual(colors.INFO_NA, face.color)
            self.assertTrue(face.text.endswith("\n…"), face.text)

    def test_every_line_fits_a_key(self):
        long = _data(
            erplibre={"erplibre": "10.20.30-rc.4", "odoo": "18.0.1.2.3"},
            system={"kernel": "6.12.10-200-generic-extra"},
        )
        for lang in ("en", "fr"):
            with mock.patch.object(i18n, "LANG", lang):
                for item in I.ITEMS:
                    for line in self.face(item, long).text.split("\n"):
                        self.assertLessEqual(len(line), I.LINE_CHARS, line)
                    self.assertLessEqual(
                        len(self.face(item, long).text.split("\n")), 3
                    )

    def test_deck(self):
        face = self.face("deck", _data())
        self.assertEqual("DECK 9.9\n0f1e2d3\nHOT", face.text)
        cold = _data(deck={"hot": False})
        self.assertEqual("DECK 9.9\n0f1e2d3", self.face("deck", cold).text)
        moved = _data(deck={"hot": False, "started": "1234567"})
        face = self.face("deck", moved)
        self.assertEqual("DECK 9.9\n0f1e2d3\nRESTART", face.text)
        self.assertEqual(colors.SURV_DEGRADED, face.color)
        nogit = _data(deck={"commit": None, "hot": False})
        self.assertEqual("DECK 9.9\nN/A", self.face("deck", nogit).text)

    def test_ext_ok(self):
        face = self.face("ext", _data())
        self.assertEqual(
            f"EXT\nON\nv4 c{dbus_mod.EXTENSION_CONTRACT}", face.text
        )
        self.assertEqual(problems.state_color("ok"), face.color)

    def test_ext_contract_mismatch(self):
        face = self.face("ext", _data(ext={"contract": "1.0"}))
        self.assertEqual(
            f"EXT\nON\nNEED {dbus_mod.EXTENSION_CONTRACT}", face.text
        )
        self.assertEqual(problems.state_color("degraded"), face.color)

    def test_ext_contract_lines_whole_in_french(self):
        with mock.patch.object(i18n, "LANG", "fr"):
            for contract in ("1.0", "9.0"):
                face = self.face("ext", _data(ext={"contract": contract}))
                detail = face.text.split("\n")[2]
                self.assertNotIn("…", detail)
                self.assertTrue(
                    detail.endswith(dbus_mod.EXTENSION_CONTRACT), detail
                )
            face = self.face("ext", _data(ext={"contract": "1.0"}))
            self.assertEqual(
                f"EXT\nACTIVE\nMIN {dbus_mod.EXTENSION_CONTRACT}", face.text
            )

    def test_ext_newer_major_contract(self):
        newer = _data(ext={"contract": "9.0"})
        face = self.face("ext", newer)
        self.assertEqual(
            f"EXT\nON\nc9.0≠{dbus_mod.EXTENSION_CONTRACT}", face.text
        )
        self.assertEqual(problems.state_color("degraded"), face.color)
        self.assertTrue(I.contract_newer("9.0", "1.7"))
        self.assertFalse(I.contract_newer("1.9", "1.7"))
        self.assertFalse(I.contract_newer(None, "1.7"))

    def test_ext_without_dbus(self):
        face = self.face("ext", _data(), dbus_ok=False)
        self.assertEqual("EXT\nON\nNO D-BUS", face.text)
        self.assertEqual(problems.state_color("degraded"), face.color)

    def test_ext_transient_state_has_its_short_word(self):
        face = self.face("ext", _data(ext={"state": "DOWNLOADING"}))
        self.assertEqual("EXT\nLOADING", face.text.split("\nv")[0])
        self.assertEqual(problems.state_color("unknown"), face.color)

    def test_ext_absent_off_and_unknown(self):
        absent = _data(ext={"status": "absent", "state": None,
                            "version": None, "contract": None})
        face = self.face("ext", absent, dbus_ok=False)
        self.assertEqual("EXT\nABSENT", face.text)
        self.assertEqual(problems.state_color("broken"), face.color)
        for state, word in (("INACTIVE", "OFF"), ("ERROR", "ERROR"),
                            ("OUT OF DATE", "OUTDATED")):
            face = self.face("ext", _data(ext={"state": state}))
            self.assertEqual(f"EXT\n{word}", face.text.split("\nv")[0])
            self.assertEqual(problems.state_color("broken"), face.color)
        unknown = _data(ext={"status": "unknown", "state": None,
                             "version": None, "contract": None})
        face = self.face("ext", unknown, dbus_ok=False)
        self.assertEqual("EXT\n?\nNO D-BUS", face.text)
        self.assertEqual(problems.state_color("unknown"), face.color)

    def test_erplibre(self):
        self.assertEqual("ERPLIBRE\n0.42.0\nODOO 17.0",
                         self.face("erplibre", _data()).text)
        none = _data(erplibre={"erplibre": None, "odoo": None})
        face = self.face("erplibre", none)
        self.assertEqual(("ERPLIBRE\nN/A", colors.INFO_NA),
                         (face.text, face.color))

    def test_system_items(self):
        data = _data()
        self.assertEqual("GNOME\n47.3\nWAYLAND",
                         self.face("gnome", data).text)
        self.assertEqual("KERNEL\n6.1.0-99", self.face("kernel", data).text)
        self.assertEqual("UPTIME\n1h 2m", self.face("uptime", data).text)
        face = self.face("load", data)
        self.assertEqual(("LOAD\n0.50\n4 CPU", colors.INFO_ITEM),
                         (face.text, face.color))
        busy = _data(system={"load": [4.0, 1, 1]})
        self.assertEqual(problems.state_color("degraded"),
                         self.face("load", busy).color)
        bare = _data(shell=None, system={
            "kernel": None, "session": None, "uptime": None, "load": None,
            "cpus": None,
        })
        for item, title in (("gnome", "GNOME"), ("kernel", "KERNEL"),
                            ("uptime", "UPTIME"), ("load", "LOAD")):
            face = self.face(item, bare)
            self.assertEqual((f"{title}\nN/A", colors.INFO_NA),
                             (face.text, face.color))

    def test_problems_count_and_colour(self):
        face = self.face("problems", None)
        self.assertEqual(("PROBLEMS\n0", problems.state_color("ok")),
                         (face.text, face.color))
        face = self.face("problems", None,
                         snapshot=_snapshot("degraded", "broken"))
        self.assertEqual(("PROBLEMS\n2", problems.state_color("broken")),
                         (face.text, face.color))

    def test_french(self):
        with mock.patch.object(i18n, "LANG", "fr"):
            self.assertEqual("EXT\nACTIVE\nD-BUS ABS",
                             self.face("ext", _data(), dbus_ok=False).text)
            self.assertEqual("ALERTES\n0", self.face("problems", None).text)
            long = _data(system={"uptime": 2 * 86400 + 7 * 3600})
            self.assertEqual("ALLUMÉ\n2j 7h", self.face("uptime", long).text)

    def test_durations(self):
        self.assertEqual("0m", I.duration(59))
        self.assertEqual("45m", I.duration(45 * 60))
        self.assertEqual("5h 12m", I.duration(5 * 3600 + 12 * 60))
        self.assertEqual("3d 4h", I.duration(3 * 86400 + 4 * 3600 + 59))

    def test_kernel_releases(self):
        self.assertEqual("6.1.0-13", I.kernel_short("6.1.0-13-demo"))
        self.assertEqual("6.11.4", I.kernel_short("6.11.4-301.fc99.x86_64"))
        self.assertEqual("6.12.1", I.kernel_short("6.12.1-demo1-1"))
        self.assertEqual("6.1.0", I.kernel_short("6.1.0"))


# ------------------------------------------------------------------ page


class PageTest(unittest.TestCase):
    def _ctx(self, geo, **kw):
        ctx = FakeCtx(geo=geo, **kw)
        st = ctx.state()
        st.data, st.offset, st.revision = _data(), 0, None
        return ctx

    def _texts(self, ctx):
        return [ctx.painted[k].text for k in range(ctx.geo.total_keys)]

    def test_a_small_deck_pages_the_items_behind_more(self):
        ctx = self._ctx(Geometry(3, 2, 6))
        I._render(ctx)
        texts = self._texts(ctx)
        self.assertEqual("BACK", texts[0])
        self.assertEqual("MORE\n1/3", texts[5])
        self.assertEqual(
            ["DECK 9.9", "EXT", "SHELL EXT", "ERPLIBRE"],
            [t.split("\n")[0] for t in texts[1:5]],
        )
        I._handle(ctx, 5)
        texts = self._texts(ctx)
        self.assertEqual("MORE\n2/3", texts[5])
        self.assertEqual(
            ["GNOME", "KERNEL", "UPTIME", "LOAD"],
            [t.split("\n")[0] for t in texts[1:5]],
        )
        I._handle(ctx, 5)
        texts = self._texts(ctx)
        self.assertEqual("MORE\n3/3", texts[5])
        self.assertEqual("PROBLEMS\n0", texts[1])
        I._handle(ctx, 5)
        self.assertEqual("MORE\n1/3", self._texts(ctx)[5])

    def test_a_large_deck_shows_every_item(self):
        ctx = self._ctx(Geometry(5, 3, 15))
        I._render(ctx)
        heads = [t.split("\n")[0] for t in self._texts(ctx)]
        self.assertEqual("BACK", heads[0])
        self.assertEqual(len(I.ITEMS), sum(1 for h in heads[1:] if h))
        self.assertNotIn("MORE", "".join(heads))

    def test_too_small_has_no_keys(self):
        self.assertIsNone(I._keys(Geometry(2, 1, 2)))

    def test_problems_opens_surveillance(self):
        ctx = self._ctx(Geometry(5, 3, 15))
        ctx.state("surveillance").offset = 3
        I._render(ctx)
        I._handle(ctx, 1 + I.ITEMS.index("problems"))
        self.assertEqual(["surveillance"], ctx.went)
        self.assertEqual(0, ctx.state("surveillance").offset)

    def test_problems_without_surveillance_does_nothing(self):
        ctx = self._ctx(Geometry(5, 3, 15), pages=("info",))
        I._render(ctx)
        I._handle(ctx, 1 + I.ITEMS.index("problems"))
        self.assertEqual([], ctx.went)

    def test_other_items_and_empty_keys_do_nothing(self):
        ctx = self._ctx(Geometry(5, 3, 15))
        I._render(ctx)
        pressing = {1 + I.ITEMS.index(i) for i in ("problems", "extensions")}
        for key in range(1, ctx.geo.total_keys):
            if key not in pressing:
                I._handle(ctx, key)
        self.assertEqual([], ctx.went)
        self.assertEqual(0, ctx.renders)
        I._handle(ctx, 0)
        self.assertEqual(["idle"], ctx.went)

    def test_shell_ext_opens_the_extensions_page(self):
        ctx = self._ctx(Geometry(5, 3, 15))
        ctx.state().ext_offset = 7
        I._render(ctx)
        I._handle(ctx, 1 + I.ITEMS.index("extensions"))
        self.assertEqual(([I.EXTENSIONS_PAGE], 0),
                         (ctx.went, ctx.state().ext_offset))

    def test_the_tick_redraws_when_the_book_changes(self):
        ctx = self._ctx(Geometry(5, 3, 15))
        I._render(ctx)
        I._tick(ctx, 0.0)
        self.assertEqual(0, ctx.renders)
        ctx._snapshot = _snapshot("broken")
        I._tick(ctx, 0.0)
        self.assertEqual(1, ctx.renders)

    def test_the_store_reports_a_change(self):
        ctx = self._ctx(Geometry(5, 3, 15))
        self.assertFalse(I._store(ctx, _data()))
        self.assertTrue(I._store(ctx, _data(shell="48.0")))


class ExtensionsPageTest(unittest.TestCase):
    def _ctx(self, geo, extensions=(), data=True):
        ctx = FakeCtx(geo=geo)
        ctx.page = I.EXTENSIONS_PAGE
        st = ctx.state()
        st.offset, st.ext_offset, st.revision = 0, 0, None
        st.data = _data(extensions=extensions) if data else None
        return ctx

    def _texts(self, ctx):
        return [ctx.painted[k].text for k in range(ctx.geo.total_keys)]

    def _name(self, face_text):
        """The name lines of an extension key, joined: all but the
        state line."""
        return " ".join(face_text.split("\n")[:-1])

    def _many(self, count):
        return I.sort_extensions([
            _ext(f"x{i:02d}@demo.invalid", f"Demo {i:02d}", i % 3 != 0,
                 "ACTIVE" if i % 3 else "INACTIVE")
            for i in range(count)
        ])

    def test_waiting_unreadable_and_empty(self):
        ctx = self._ctx(Geometry(3, 2, 6), data=False)
        ctx.render()
        self.assertEqual(["BACK", "SHELL EXT\n…", "", "", "", ""],
                         self._texts(ctx))
        ctx = self._ctx(Geometry(3, 2, 6), extensions=None)
        ctx.render()
        self.assertEqual("SHELL EXT\nN/A", self._texts(ctx)[1])
        ctx = self._ctx(Geometry(3, 2, 6), extensions=[])
        ctx.render()
        self.assertEqual("SHELL EXT\nNONE", self._texts(ctx)[1])
        I._handle_extensions(ctx, 1)
        self.assertEqual(([], 1), (ctx.went, ctx.renders))

    def test_one_key_per_extension_in_order(self):
        ctx = self._ctx(Geometry(5, 3, 15),
                        extensions=I.sort_extensions(EXTENSIONS))
        ctx.render()
        texts = self._texts(ctx)
        self.assertEqual(
            ["BACK", "Demo One\nON", "Demo Two\nON", "Demo\nThree\nOFF"],
            texts[:4],
        )
        self.assertEqual([""] * 11, texts[4:])
        self.assertEqual(colors.INFO_EXT_OFF, ctx.painted[3].color)

    def test_a_small_deck_pages_behind_more(self):
        exts = self._many(9)
        ctx = self._ctx(Geometry(3, 2, 6), extensions=exts)
        ctx.render()
        seen = []
        for page in range(1, 4):
            texts = self._texts(ctx)
            self.assertEqual("BACK", texts[0])
            self.assertEqual(f"MORE\n{page}/3", texts[5])
            seen += [self._name(t) for t in texts[1:5] if t]
            I._handle_extensions(ctx, 5)
        self.assertEqual([e["name"] for e in exts], seen)
        self.assertEqual("MORE\n1/3", self._texts(ctx)[5])

    def test_a_large_deck_shows_every_extension(self):
        exts = self._many(31)
        ctx = self._ctx(Geometry(8, 4, 32), extensions=exts)
        ctx.render()
        texts = self._texts(ctx)
        self.assertNotIn("MORE", "".join(texts))
        self.assertEqual(
            [e["name"] for e in exts],
            [self._name(t) for t in texts[1:]],
        )

    def test_back_returns_to_info(self):
        ctx = self._ctx(Geometry(5, 3, 15), extensions=EXTENSIONS)
        ctx.state().offset = 4
        ctx.render()
        I._handle_extensions(ctx, 0)
        self.assertEqual(["info"], ctx.went)
        self.assertEqual(4, ctx.state().offset)

    def test_an_extension_key_opens_its_page_and_runs_nothing(self):
        exts = I.sort_extensions(EXTENSIONS)
        ctx = self._ctx(Geometry(5, 3, 15), extensions=exts)
        ctx.render()
        ctx.state().armed_until = 1.0
        with mock.patch.object(I.subprocess, "run") as run, \
                mock.patch.object(I.subprocess, "Popen") as popen:
            I._handle_extensions(ctx, 3)
        self.assertEqual([I.EXTENSION_PAGE], ctx.went)
        self.assertEqual((exts[2]["uuid"], None),
                         (ctx.state().ext_uuid, ctx.state().armed_until))
        run.assert_not_called()
        popen.assert_not_called()

    def test_an_empty_key_changes_nothing(self):
        ctx = self._ctx(Geometry(5, 3, 15), extensions=EXTENSIONS)
        ctx.render()
        before = (dict(ctx.painted), dict(vars(ctx.state())))
        for key in range(len(EXTENSIONS) + 1, ctx.geo.total_keys):
            I._handle_extensions(ctx, key)
        self.assertEqual([], ctx.went)
        self.assertEqual(1, ctx.renders)
        self.assertEqual(before, (ctx.painted, vars(ctx.state())))

    def test_a_press_on_a_later_screen_opens_the_extension_shown(self):
        exts = self._many(9)
        ctx = self._ctx(Geometry(3, 2, 6), extensions=exts)
        ctx.render()
        I._handle_extensions(ctx, 5)  # MORE: the second screen
        I._handle_extensions(ctx, 2)
        self.assertEqual(exts[5]["uuid"], ctx.state().ext_uuid)

    def test_the_poll_runs_on_the_three_pages(self):
        ctx = FakeCtx()
        self.assertTrue(I._shown(ctx))
        ctx.page = I.EXTENSIONS_PAGE
        self.assertTrue(I._shown(ctx))
        ctx.page = I.EXTENSION_PAGE
        self.assertTrue(I._shown(ctx))
        ctx.page = "idle"
        self.assertFalse(I._shown(ctx))

    def test_too_small_goes_home(self):
        ctx = self._ctx(Geometry(2, 1, 2), extensions=EXTENSIONS)
        I._handle_extensions(ctx, 0)
        self.assertEqual(["idle"], ctx.went)


class ExtensionCtx(FakeCtx):
    """FakeCtx on the extension page, with the jobs it starts kept in
    `jobs` (work, then) and its flashes in `flashes`."""

    def __init__(self, geo=Geometry(5, 3, 15)):
        super().__init__(geo=geo)
        self.page = I.EXTENSION_PAGE
        self.keys = I._extension_keys(geo)
        self.jobs = []
        self.flashes = []
        self.logged = []
        self.dbus = FakeDbus([])

    def run_blocking(self, work, then=None):
        self.jobs.append((work, then))
        return True

    def flash(self, ok, reason=None, grace=True):
        self.flashes.append((ok, reason))

    def log(self, msg):
        self.logged.append(msg)

    def set_key(self, key, face, text="", *rest):
        self.painted[key] = face if isinstance(face, I.KeyFace) else (
            I.KeyFace(face, text)
        )


def _ext_with(uuid, enabled, prefs=False, name="Demo Ext"):
    return dict(_ext(uuid, name, enabled,
                     "ACTIVE" if enabled else "INACTIVE"), prefs=prefs)


DEMO_UUID = "demo@demo.invalid"
RELOAD_UUID = "erplibre-home-reload-1700000000@technolibre.ca"


class ExtensionCommandTest(unittest.TestCase):
    def test_prefs_is_a_prefs_js_in_the_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            ext = dict(_ext(DEMO_UUID, "Demo", True, "ACTIVE"), path=tmp)
            self.assertFalse(I.has_prefs(ext))
            Path(tmp, "prefs.js").write_text("// demo\n", encoding="utf-8")
            self.assertTrue(I.has_prefs(ext))
        self.assertFalse(I.has_prefs(_ext(DEMO_UUID, "Demo", True, None)))

    def test_the_list_marks_the_extensions_with_prefs(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "prefs.js").write_text("// demo\n", encoding="utf-8")
            text = LIST_TEXT.replace("/srv/demo/zeta", tmp)

            def run(argv, **kw):
                return subprocess.CompletedProcess(argv, 0, text, "")

            with mock.patch.object(I.shutil, "which", lambda n: "/x"), \
                    mock.patch.object(I.subprocess, "run", run):
                out = I.read_extensions([].append)
        self.assertEqual(
            {"alpha@demo.invalid": False, "bare@demo.invalid": False,
             "zeta@demo.invalid": True},
            {e["uuid"]: e["prefs"] for e in out},
        )

    def test_own_extension_and_its_hot_copies(self):
        self.assertTrue(I.own_extension(dbus_mod.EXTENSION_UUID))
        self.assertTrue(I.own_extension(RELOAD_UUID))
        self.assertFalse(I.own_extension(DEMO_UUID))
        self.assertFalse(I.own_extension("erplibre-homely@demo.invalid"))

    def test_each_verb_runs_with_timeout_and_locale(self):
        for verb in ("enable", "disable", "prefs"):
            seen = {}

            def run(argv, **kw):
                seen.update(argv=argv, **kw)
                return subprocess.CompletedProcess(argv, 0, "", "")

            logged = []
            with mock.patch.object(I.subprocess, "run", run):
                self.assertEqual(I.DONE, I.run_extension_command(
                    verb, DEMO_UUID, logged.append))
            self.assertEqual(["gnome-extensions", verb, DEMO_UUID],
                             seen["argv"])
            self.assertEqual("C.UTF-8", seen["env"]["LC_ALL"])
            self.assertEqual(I.COMMAND_TIMEOUT_SEC, seen["timeout"])
            self.assertEqual([], logged)

    def test_a_failure_is_false_and_logged(self):
        def run(argv, **kw):
            return subprocess.CompletedProcess(argv, 2, "", "no prefs\n")

        logged = []
        with mock.patch.object(I.subprocess, "run", run):
            self.assertEqual(I.FAILED, I.run_extension_command(
                "prefs", DEMO_UUID, logged.append))
        self.assertEqual(
            [f"gnome-extensions prefs {DEMO_UUID} exit 2: no prefs"], logged
        )

        def timeout(argv, **kw):
            raise subprocess.TimeoutExpired(argv, 5)

        logged = []
        with mock.patch.object(I.subprocess, "run", timeout):
            self.assertEqual(I.FAILED, I.run_extension_command(
                "enable", DEMO_UUID, logged.append))
        self.assertEqual(1, len(logged))

    def test_another_verb_or_an_option_uuid_runs_nothing(self):
        with mock.patch.object(I.subprocess, "run") as run:
            logged = []
            self.assertEqual(I.FAILED, I.run_extension_command(
                "uninstall", DEMO_UUID, logged.append))
            self.assertEqual(I.FAILED, I.run_extension_command(
                "disable", "--user", logged.append))
        run.assert_not_called()
        self.assertEqual(2, len(logged))

    def test_a_prefs_window_already_open_is_its_own_outcome(self):
        """GNOME's refusal of a second preferences window reads
        PREFS_OPEN, written by the caller; the same words from another
        verb, or another prefs failure, stay FAILED."""
        said = (f"Failed to open prefs for extension \u201c{DEMO_UUID}"
                f"\u201d: {I.PREFS_ALREADY_SHOWN}\n")

        def run(argv, **kw):
            return subprocess.CompletedProcess(argv, 2, "", said)

        logged = []
        with mock.patch.object(I.subprocess, "run", run):
            self.assertEqual(I.PREFS_OPEN, I.run_extension_command(
                "prefs", DEMO_UUID, logged.append))
            self.assertEqual([], logged)
            self.assertEqual(I.FAILED, I.run_extension_command(
                "enable", DEMO_UUID, logged.append))
        self.assertEqual(1, len(logged))


class FakeDbus:
    """dbus.call() answering ListWindows with `windows` (None: an
    error) and FocusWindowById with `focused`; the calls in `calls`."""

    def __init__(self, windows=None, focused=True):
        self.windows, self.focused, self.calls = windows, focused, []

    def call(self, method, *args, timeout=3):
        self.calls.append((method, *args))
        if method == "ListWindows":
            if self.windows is None:
                return dbus_mod.Reply(1, "", "no object")
            return dbus_mod.Reply(0, S.gvariant_string(
                json.dumps(self.windows)))
        if method == "FocusWindowById":
            return dbus_mod.Reply(0, f"({str(self.focused).lower()},)")
        return dbus_mod.Reply(1, "", "unexpected")


PREFS_WINDOW = {"id": 42, "wm_class": "org.gnome.Shell.Extensions",
                "title": "Demo Ext"}
OTHER_WINDOW = {"id": 7, "wm_class": "org.demo.Editor", "title": "x"}


class FocusPrefsWindowTest(unittest.TestCase):
    def test_focuses_the_window_of_the_extension_service(self):
        dbus = FakeDbus([OTHER_WINDOW, PREFS_WINDOW])
        self.assertTrue(I.focus_prefs_window(dbus))
        self.assertEqual([("ListWindows",), ("FocusWindowById", "42")],
                         dbus.calls)

    def test_no_such_window_or_no_answer(self):
        for windows in ([OTHER_WINDOW], None, {"id": 1}):
            dbus = FakeDbus(windows)
            self.assertFalse(I.focus_prefs_window(dbus))
            self.assertEqual([("ListWindows",)], dbus.calls)

    def test_an_unreadable_answer(self):
        dbus = FakeDbus()
        dbus.call = lambda *a, **k: dbus_mod.Reply(0, "('not json',)")
        self.assertFalse(I.focus_prefs_window(dbus))

    def test_focus_refused(self):
        self.assertFalse(I.focus_prefs_window(
            FakeDbus([PREFS_WINDOW], focused=False)))


class ExtensionPageTest(unittest.TestCase):
    def _ctx(self, *exts, geo=Geometry(5, 3, 15), uuid=DEMO_UUID,
             data=True):
        ctx = ExtensionCtx(geo)
        st = ctx.state()
        st.offset, st.ext_offset, st.revision = 0, 0, None
        st.data = _data(extensions=list(exts)) if data else None
        st.ext_uuid, st.armed_until = uuid, None
        return ctx

    def _texts(self, ctx):
        return [ctx.painted[k].text for k in range(ctx.geo.total_keys)]

    def _run_job(self, ctx, listed):
        """Run the job the page started under a stubbed subprocess.run,
        which answers the list with `listed`, then hand back its
        result; the argvs it ran."""
        (work, then), = ctx.jobs
        ctx.jobs.clear()
        argvs = []

        def run(argv, **kw):
            argvs.append(argv)
            out = listed if argv[1] == "list" else ""
            return subprocess.CompletedProcess(argv, 0, out, "")

        with mock.patch.object(I.shutil, "which", lambda n: "/x"), \
                mock.patch.object(I.subprocess, "run", run):
            result = work()
        then(ctx, result, None)
        return argvs

    def test_an_enabled_extension_with_prefs(self):
        ctx = self._ctx(_ext_with(DEMO_UUID, True, prefs=True))
        ctx.render()
        texts = self._texts(ctx)
        self.assertEqual(
            ["BACK", "Demo Ext\nON", "DISABLE", "PREFS"], texts[:4]
        )
        self.assertEqual([""] * 11, texts[4:])
        self.assertEqual(colors.INFO_EXT_DISABLE, ctx.painted[2].color)
        self.assertEqual(colors.INFO_EXT_PREFS, ctx.painted[3].color)

    def test_a_disabled_extension_without_prefs(self):
        ctx = self._ctx(_ext_with(DEMO_UUID, False))
        ctx.render()
        self.assertEqual(["BACK", "Demo Ext\nOFF", "ENABLE", ""],
                         self._texts(ctx)[:4])
        self.assertEqual(colors.INFO_EXT_ENABLE, ctx.painted[2].color)

    def test_waiting_and_unreadable(self):
        ctx = self._ctx(data=False)
        ctx.render()
        self.assertEqual(["BACK", "SHELL EXT\n…", "", ""],
                         self._texts(ctx)[:4])
        ctx = self._ctx()
        ctx.state().data = _data(extensions=None)
        ctx.render()
        self.assertEqual("SHELL EXT\nN/A", self._texts(ctx)[1])
        for key in range(1, 4):
            I._handle_extension(ctx, key)
        self.assertEqual(([], []), (ctx.jobs, ctx.went))

    def test_too_small(self):
        ctx = self._ctx(_ext_with(DEMO_UUID, True), geo=Geometry(3, 1, 3))
        self.assertIsNone(ctx.keys)
        ctx.render()
        self.assertEqual("DECK\nTOO\nSMALL", self._texts(ctx)[1])
        I._handle_extension(ctx, 1)
        self.assertEqual(["idle"], ctx.went)
        self.assertIsNotNone(I._extension_keys(Geometry(2, 2, 4)))

    def test_back_returns_to_the_list(self):
        ctx = self._ctx(_ext_with(DEMO_UUID, True))
        I._handle_extension(ctx, 0)
        self.assertEqual([I.EXTENSIONS_PAGE], ctx.went)

    def test_disable_runs_then_reads_the_list_again(self):
        ctx = self._ctx(_ext_with(DEMO_UUID, True))
        I._handle_extension(ctx, 2)
        listed = (f"{DEMO_UUID}\n  Name: Demo Ext\n  Enabled: No\n"
                  "  State: INACTIVE\n")
        argvs = self._run_job(ctx, listed)
        self.assertEqual(
            [["gnome-extensions", "disable", DEMO_UUID],
             ["gnome-extensions", "list", "--details"]],
            argvs,
        )
        self.assertEqual([(True, None)], ctx.flashes)
        ctx.page = I.EXTENSION_PAGE
        ctx.render()
        self.assertEqual(["Demo Ext\nOFF", "ENABLE"],
                         self._texts(ctx)[1:3])

    def test_enable_and_prefs(self):
        ctx = self._ctx(_ext_with(DEMO_UUID, False, prefs=True))
        I._handle_extension(ctx, 2)
        argvs = self._run_job(ctx, "")
        self.assertEqual(["gnome-extensions", "enable", DEMO_UUID],
                         argvs[0])
        ctx = self._ctx(_ext_with(DEMO_UUID, True, prefs=True))
        before = ctx.state().data
        I._handle_extension(ctx, 3)
        argvs = self._run_job(ctx, "")
        self.assertEqual([["gnome-extensions", "prefs", DEMO_UUID]], argvs)
        self.assertIs(before, ctx.state().data)
        self.assertEqual([(True, None)], ctx.flashes)

    def test_prefs_without_preferences_and_the_face_do_nothing(self):
        ctx = self._ctx(_ext_with(DEMO_UUID, True))
        I._handle_extension(ctx, 3)
        I._handle_extension(ctx, 1)
        self.assertEqual(([], []), (ctx.jobs, ctx.went))

    def test_a_failed_command_flashes_err(self):
        ctx = self._ctx(_ext_with(DEMO_UUID, True))
        I._handle_extension(ctx, 2)
        (work, then), = ctx.jobs
        then(ctx, (I.FAILED, None), None)
        then(ctx, None, RuntimeError("boom"))
        self.assertEqual(
            [(False, f"gnome-extensions disable {DEMO_UUID} failed"),
             (False, f"gnome-extensions disable {DEMO_UUID} failed: "
                     "RuntimeError('boom')")],
            ctx.flashes,
        )

    def _prefs_job(self, ctx, stderr, windows):
        """Press PREFS, run its job with gnome-extensions prefs failing
        with `stderr` and ListWindows answering `windows`."""
        ctx.dbus = FakeDbus(windows)
        I._handle_extension(ctx, 3)
        (work, then), = ctx.jobs
        ctx.jobs.clear()

        def run(argv, **kw):
            return subprocess.CompletedProcess(argv, 2, "", stderr)

        with mock.patch.object(I.subprocess, "run", run), \
                mock.patch.object(I.time, "monotonic", lambda: 100.0):
            result = work()
            then(ctx, result, None)

    def test_prefs_already_open_focuses_it_and_says_so(self):
        ctx = self._ctx(_ext_with(RELOAD_UUID, True, prefs=True),
                        uuid=RELOAD_UUID)
        self._prefs_job(ctx, f"{I.PREFS_ALREADY_SHOWN}\n",
                        [OTHER_WINDOW, PREFS_WINDOW])
        self.assertEqual([("ListWindows",), ("FocusWindowById", "42")],
                         ctx.dbus.calls)
        self.assertEqual([], ctx.flashes)
        self.assertEqual(1, len(ctx.logged))
        self.assertIn("close it first (brought forward)", ctx.logged[0])
        with mock.patch.object(I.time, "monotonic", lambda: 101.0):
            ctx.render()
        self.assertEqual("PREFS\nOPEN", self._texts(ctx)[3])
        self.assertEqual(colors.INFO_EXT_PREFS_OPEN, ctx.painted[3].color)
        I._tick_extension(ctx, 100.0 + I.PREFS_OPEN_SEC - 0.1)
        self.assertIsNotNone(ctx.state().prefs_open_until)
        I._tick_extension(ctx, 100.0 + I.PREFS_OPEN_SEC)
        self.assertIsNone(ctx.state().prefs_open_until)
        self.assertEqual("PREFS", self._texts(ctx)[3])
        self.assertEqual(colors.INFO_EXT_PREFS, ctx.painted[3].color)

    def test_prefs_already_open_but_not_listed(self):
        ctx = self._ctx(_ext_with(DEMO_UUID, True, prefs=True))
        self._prefs_job(ctx, I.PREFS_ALREADY_SHOWN, [OTHER_WINDOW])
        self.assertEqual([("ListWindows",)], ctx.dbus.calls)
        self.assertEqual([], ctx.flashes)
        self.assertIn("(not brought forward: not listed, or no answer)", ctx.logged[0])
        with mock.patch.object(I.time, "monotonic", lambda: 101.0):
            ctx.render()
        self.assertEqual("PREFS\nOPEN", self._texts(ctx)[3])

    def test_another_prefs_failure_flashes_err(self):
        ctx = self._ctx(_ext_with(DEMO_UUID, True, prefs=True))
        self._prefs_job(ctx, "no prefs\n", [PREFS_WINDOW])
        self.assertEqual([], ctx.dbus.calls)
        self.assertEqual(
            [(False, f"gnome-extensions prefs {DEMO_UUID} failed")],
            ctx.flashes,
        )
        self.assertIsNone(getattr(ctx.state(), "prefs_open_until", None))
        self.assertEqual("PREFS", self._texts(ctx)[3])

    def test_the_job_acts_on_the_extension_of_the_press(self):
        """A read that lands while the job runs changes neither the
        verb nor the uuid it runs."""
        ctx = self._ctx(_ext_with(DEMO_UUID, True))
        I._handle_extension(ctx, 2)
        ctx.state().ext_uuid = "other@demo.invalid"
        ctx.state().data = _data(extensions=[
            _ext_with(DEMO_UUID, False)])
        argvs = self._run_job(ctx, "")
        self.assertEqual(["gnome-extensions", "disable", DEMO_UUID],
                         argvs[0])

    def _own(self, uuid=dbus_mod.EXTENSION_UUID):
        return self._ctx(_ext_with(uuid, True, name="ERPLibre Home"),
                         uuid=uuid)

    def test_disabling_erplibre_home_waits_for_a_second_press(self):
        for uuid in (dbus_mod.EXTENSION_UUID, RELOAD_UUID):
            ctx = self._own(uuid)
            with mock.patch.object(I.time, "monotonic", lambda: 100.0):
                I._handle_extension(ctx, 2)
            self.assertEqual([], ctx.jobs)
            self.assertEqual("DISABLE\nSURE?", self._texts(ctx)[2])
            self.assertEqual(colors.CANCEL, ctx.painted[2].color)
            with mock.patch.object(
                I.time, "monotonic", lambda: 100.0 + I.CONFIRM_SEC - 0.1
            ):
                I._handle_extension(ctx, 2)
            argvs = self._run_job(ctx, "")
            self.assertEqual(["gnome-extensions", "disable", uuid],
                             argvs[0])
            self.assertIsNone(ctx.state().armed_until)

    def test_the_confirmation_runs_out(self):
        ctx = self._own()
        with mock.patch.object(I.time, "monotonic", lambda: 100.0):
            I._handle_extension(ctx, 2)
        I._tick_extension(ctx, 100.0 + I.CONFIRM_SEC - 0.1)
        self.assertEqual("DISABLE\nSURE?", self._texts(ctx)[2])
        I._tick_extension(ctx, 100.0 + I.CONFIRM_SEC)
        self.assertEqual("DISABLE", self._texts(ctx)[2])
        with mock.patch.object(
            I.time, "monotonic", lambda: 100.0 + I.CONFIRM_SEC
        ):
            I._handle_extension(ctx, 2)  # armed again, nothing runs
        self.assertEqual([], ctx.jobs)

    def test_another_key_disarms(self):
        ctx = self._own()
        with mock.patch.object(I.time, "monotonic", lambda: 100.0):
            I._handle_extension(ctx, 2)
            I._handle_extension(ctx, 1)
            self.assertEqual("DISABLE", self._texts(ctx)[2])
            I._handle_extension(ctx, 2)
        self.assertEqual([], ctx.jobs)

    def test_enabling_erplibre_home_needs_no_confirmation(self):
        ctx = self._ctx(_ext_with(dbus_mod.EXTENSION_UUID, False),
                        uuid=dbus_mod.EXTENSION_UUID)
        I._handle_extension(ctx, 2)
        self.assertEqual(1, len(ctx.jobs))

    def test_an_extension_gone_returns_to_the_list(self):
        ctx = self._ctx(_ext_with(DEMO_UUID, True))
        I._tick_extension(ctx, 0.0)
        self.assertEqual([], ctx.went)
        ctx.state().data = _data(extensions=None)
        I._tick_extension(ctx, 0.0)
        self.assertEqual([], ctx.went)
        ctx.state().data = _data(extensions=[_ext_with("x@demo.invalid",
                                                       True)])
        I._tick_extension(ctx, 0.0)
        self.assertEqual([I.EXTENSIONS_PAGE], ctx.went)


class HomeAndLabelsTest(unittest.TestCase):
    def test_the_home_button(self):
        face = I._home_face(FakeCtx())
        self.assertEqual((colors.INFO_TITLE, "INFO", "info"),
                         (face.color, face.text, face.icon))
        ctx = FakeCtx()
        ctx.state().offset = 4
        I._home_press(ctx)
        self.assertEqual((0, ["info"]), (ctx.state().offset, ctx.went))

    def test_the_icon_draws(self):
        draw = S.FakeDraw()
        icons.ICONS["info"](draw, 72, 72)
        self.assertTrue(draw.ops)

    def test_every_info_label_has_its_french(self):
        fr = i18n.LABELS["fr"]
        labels = {"INFO", "DECK", "EXT", "ERPLIBRE", "ODOO", "GNOME",
                  "KERNEL", "UPTIME", "LOAD", "PROBLEMS", "HOT", "RESTART",
                  "NEED", "NO D-BUS", "CPU", "N/A", "MORE", "BACK",
                  "SHELL EXT", "NONE", "ENABLE", "DISABLE", "SURE?",
                  "PREFS", "OPEN"}
        labels |= {word for word, _ in I.EXT_STATES.values()}
        labels |= set(I.EXT_TRANSIENT.values())
        labels.add("ABSENT")
        for label in sorted(labels):
            self.assertIn(label, fr, label)
            self.assertLessEqual(len(fr[label]), I.LINE_CHARS, label)
        for label in ("{n} ON", "{n} OFF", "{n} ERROR"):
            self.assertIn(label, fr, label)
            self.assertLessEqual(len(fr[label].format(n=99)), I.LINE_CHARS,
                                 label)


if __name__ == "__main__":
    unittest.main()
