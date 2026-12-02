#!/usr/bin/env python3
# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The Info plugin.

The page itself is pinned by the info__* goldens of
test_erplibre_streamdeck_pages; this file checks what a golden does not
show: the parsing of `gnome-extensions info` and of a CONTRACT.md, the
commit read from a clone's .git, the face of each item for a sound, a
mismatched and an absent source, the paging and the PROBLEMS press.
Every value is invented."""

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

    def home(self):
        self.went.append("idle")

    def render(self):
        self.renders += 1
        I._render(self)

    def set_key(self, key, face):
        self.painted[key] = face


def _data(**over):
    data = {
        "deck": {"contract": "9.9", "commit": "0f1e2d3", "started":
                 "0f1e2d3", "hot": True},
        "ext": {"status": "found", "state": "ACTIVE", "version": "4",
                "contract": dbus_mod.EXTENSION_CONTRACT},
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
        self.assertEqual("MORE\n1/2", texts[5])
        self.assertTrue(texts[1].startswith("DECK"))
        I._handle(ctx, 5)
        texts = self._texts(ctx)
        self.assertEqual("MORE\n2/2", texts[5])
        self.assertEqual(
            ["KERNEL", "UPTIME", "LOAD", "PROBLEMS"],
            [t.split("\n")[0] for t in texts[1:5]],
        )
        I._handle(ctx, 5)
        self.assertEqual("MORE\n1/2", self._texts(ctx)[5])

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
        for key in range(1, ctx.geo.total_keys):
            if key != 1 + I.ITEMS.index("problems"):
                I._handle(ctx, key)
        self.assertEqual([], ctx.went)
        self.assertEqual(0, ctx.renders)
        I._handle(ctx, 0)
        self.assertEqual(["idle"], ctx.went)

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
                  "NEED", "NO D-BUS", "CPU", "N/A", "MORE", "BACK"}
        labels |= {word for word, _ in I.EXT_STATES.values()}
        labels.add("ABSENT")
        for label in sorted(labels):
            self.assertIn(label, fr, label)
            self.assertLessEqual(len(fr[label]), I.LINE_CHARS, label)


if __name__ == "__main__":
    unittest.main()
