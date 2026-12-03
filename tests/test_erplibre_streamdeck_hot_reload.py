#!/usr/bin/env python3
# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Hot reload: the source watcher, the Reloader's checks and SIGHUP, and
main()'s clean shutdown before the exec. No test execs: os.execv is
always a fake, and the package's own files are never watched."""

import ast
import contextlib
import json
import importlib.util
import io
import os
import signal
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import streamdeck_stubs as S  # noqa: E402

app = S.load_package()

from erplibre_streamdeck import hot_reload as H  # noqa: E402
from erplibre_streamdeck import kernel as K  # noqa: E402
from erplibre_streamdeck.plugin import (  # noqa: E402
    LoadedPlugin,
    Plugin,
    PLUGIN_API,
)
from erplibre_streamdeck.ui import render  # noqa: E402

GOOD = "VALUE = 1\n"
BAD = "def broken(:\n"


class Tree:
    """A fake deck repository: root/pkg/ (with plugins/ and
    __pycache__/), root/top.py, a user plugin directory and a checkout's
    script/ directory; a clock the test moves, which also stamps the
    mtimes."""

    def __init__(self, case):
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "deck"
        self.pkg = self.root / "pkg"
        self.user = Path(tmp.name) / "conf" / "deck-plugins"
        self.script = Path(tmp.name) / "checkout" / "script"
        for d in (self.pkg / "plugins", self.pkg / "__pycache__", self.user,
                  self.script / "todo"):
            d.mkdir(parents=True)
        self.now = 1_800_000_000.0
        self.write("pkg/__init__.py", GOOD)
        self.write("pkg/kernel.py", GOOD)
        self.write("pkg/plugins/bluetooth.py", GOOD)
        self.write("top.py", GOOD)
        self.top_module = types.SimpleNamespace(
            __file__=str(self.root / "top.py")
        )
        self.modules = {"top": self.top_module}
        self.now += 100

    def path(self, rel):
        return self.root / rel

    def write(self, rel, text, age=0.0):
        """Write `rel` under root with an mtime `age` seconds before the
        clock."""
        p = self.root / rel if not rel.startswith("/") else Path(rel)
        p.write_text(text)
        stamp = self.now - age
        os.utime(p, (stamp, stamp))
        return p

    def watcher(self, settle_sec=1.0, clock=None):
        self.expected = {}
        return H.SourceWatcher(
            package_dir=self.pkg, user_dir=self.user, root_dir=self.root,
            modules=lambda: self.modules,
            clock=clock or (lambda: self.now),
            settle_sec=settle_sec, extra_dirs=[self.script],
            expected=lambda: self.expected,
        )

    def expect(self, path):
        """hot_reload.expect(path), into this tree's registry."""
        with mock.patch.dict(H._EXPECTED, clear=True):
            H.expect(path)
            self.expected.update(H._EXPECTED)

    def settle(self, watcher, check=None):
        """Two polls 1 s apart: what poll() gives once the files have
        held still for settle_sec."""
        check = check or accept
        first = watcher.poll(check)
        self.now += 1.0
        return first, watcher.poll(check)


def accept(_files):
    return None


class WatcherTest(unittest.TestCase):
    def setUp(self):
        self.tree = Tree(self)
        self.journal = io.StringIO()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(contextlib.redirect_stderr(self.journal))

    def test_nothing_changed_nothing_due(self):
        w = self.tree.watcher()
        self.assertIsNone(w.poll(accept))

    def test_a_changed_plugin_is_named_relative_to_the_repository(self):
        w = self.tree.watcher()
        self.tree.write("pkg/plugins/bluetooth.py", "VALUE = 2\n", age=5)
        self.assertEqual(
            (None, ["pkg/plugins/bluetooth.py"]), self.tree.settle(w)
        )

    def test_a_same_size_rewrite_counts_by_its_mtime(self):
        w = self.tree.watcher()
        self.tree.write("pkg/kernel.py", "VALUE = 2\n", age=-50)
        self.tree.now += 60
        self.assertEqual((None, ["pkg/kernel.py"]), self.tree.settle(w))

    def test_added_and_removed_files_count(self):
        w = self.tree.watcher()
        self.tree.write("pkg/plugins/new.py", GOOD, age=5)
        self.tree.path("pkg/kernel.py").unlink()
        self.assertEqual(
            (None, ["pkg/kernel.py", "pkg/plugins/new.py"]),
            self.tree.settle(w),
        )

    def test_pycache_dotfiles_and_other_suffixes_are_ignored(self):
        w = self.tree.watcher()
        self.tree.write("pkg/__pycache__/kernel.cpython-315.pyc", "x", 5)
        self.tree.write("pkg/__pycache__/stray.py", GOOD, 5)
        self.tree.write("pkg/.#kernel.py", "lock", 5)
        self.tree.write("pkg/kernel.py~", "backup", 5)
        self.tree.write("pkg/plugins/notes.txt", "x", 5)
        self.assertEqual((None, None), self.tree.settle(w))

    def test_the_user_plugin_directory_is_watched(self):
        w = self.tree.watcher()
        self.tree.write(str(self.tree.user / "mine.py"), GOOD, age=5)
        self.assertEqual(
            (None, ["deck-plugins/mine.py"]), self.tree.settle(w)
        )

    def test_an_imported_root_module_is_watched(self):
        w = self.tree.watcher()
        self.tree.write("top.py", "VALUE = 2\n", age=5)
        self.assertEqual((None, ["top.py"]), self.tree.settle(w))

    def test_a_root_module_that_is_not_imported_is_not_watched(self):
        self.tree.write("other.py", GOOD)
        w = self.tree.watcher()
        self.tree.write("other.py", "VALUE = 2\n", age=5)
        self.assertEqual((None, None), self.tree.settle(w))

    def test_a_module_imported_later_joins_the_baseline(self):
        """A lazy import is not a change: the file was there all along."""
        self.tree.write("late.py", GOOD)
        w = self.tree.watcher()
        self.tree.modules["late"] = types.SimpleNamespace(
            __file__=str(self.tree.path("late.py"))
        )
        self.assertEqual((None, None), self.tree.settle(w))
        self.tree.write("late.py", "VALUE = 2\n", age=5)
        self.assertEqual((None, ["late.py"]), self.tree.settle(w))

    def test_a_checkout_module_the_deck_imported_is_watched(self):
        """A module the deck loads from the ERPLibre checkout's script/
        (the Resources plugin's system_resources) is code a restart
        would pick up: named relative to the checkout."""
        loaded = self.tree.script / "todo" / "system_resources.py"
        self.tree.write(str(loaded), GOOD)
        w = self.tree.watcher()
        self.tree.modules["erplibre_system_resources"] = (
            types.SimpleNamespace(__file__=str(loaded))
        )
        self.assertEqual((None, None), self.tree.settle(w))
        self.tree.write(str(loaded), "VALUE = 2\n", age=5)
        self.assertEqual(
            (None, ["script/todo/system_resources.py"]), self.tree.settle(w)
        )

    def test_a_checkout_module_not_imported_is_not_watched(self):
        other = self.tree.write(str(self.tree.script / "todo" / "x.py"), GOOD)
        w = self.tree.watcher()
        self.tree.write(str(other), "VALUE = 2\n", age=5)
        self.assertEqual((None, None), self.tree.settle(w))

    def test_an_expected_module_that_appears_is_a_change(self):
        """The Resources plugin found no system_resources at its start
        (a branch without it): its arrival reloads, so that it loads."""
        wanted = self.tree.script / "todo" / "system_resources.py"
        w = self.tree.watcher()
        self.tree.expect(wanted)
        self.assertEqual({str(wanted): None}, self.tree.expected)
        self.assertEqual((None, None), self.tree.settle(w))
        self.tree.write(str(wanted), GOOD, age=5)
        self.assertEqual(
            (None, ["script/todo/system_resources.py"]), self.tree.settle(w)
        )

    def test_an_expected_file_refused_as_it_is_waits_for_its_change(self):
        """A module present but refused is no change as it stands: only
        its next write reloads, never a loop on the same file."""
        wanted = self.tree.write(
            str(self.tree.script / "todo" / "system_resources.py"), BAD
        )
        w = self.tree.watcher()
        self.tree.expect(wanted)
        self.assertEqual((None, None), self.tree.settle(w))
        self.tree.write(str(wanted), GOOD, age=5)
        self.assertEqual(
            (None, ["script/todo/system_resources.py"]), self.tree.settle(w)
        )

    def test_a_fresh_write_waits_until_it_settles(self):
        """An editor writes in several steps: each new step starts the
        wait again, and the change is reloaded once the files held
        still for settle_sec."""
        w = self.tree.watcher(settle_sec=1.0)
        self.tree.write("pkg/kernel.py", "VALUE = 2\n")
        self.assertIsNone(w.poll(accept))
        self.tree.now += 0.5
        self.tree.write("pkg/plugins/bluetooth.py", "V = 3\n")
        self.assertIsNone(w.poll(accept))
        self.tree.now += 0.6
        self.assertIsNone(w.poll(accept))
        self.tree.now += 0.4
        self.assertEqual(
            ["pkg/kernel.py", "pkg/plugins/bluetooth.py"], w.poll(accept)
        )

    def test_old_mtimes_still_wait(self):
        """cp -p, rsync -a and tar keep the source's mtimes: a file that
        lands with a day-old mtime in the middle of an update is not
        settled on sight."""
        w = self.tree.watcher(settle_sec=1.0)
        self.tree.write("pkg/kernel.py", "VALUE = 2\n", age=86400)
        self.assertIsNone(w.poll(accept))
        self.tree.write("pkg/plugins/bluetooth.py", "V = 3\n", age=86400)
        self.tree.now += 1.0
        self.assertIsNone(w.poll(accept), "second file reset the wait")
        self.tree.now += 1.0
        self.assertEqual(
            ["pkg/kernel.py", "pkg/plugins/bluetooth.py"], w.poll(accept)
        )

    def test_a_removed_file_waits_too(self):
        """A save by rename removes the file for an instant: its absence
        is a state that must hold still like any other."""
        w = self.tree.watcher()
        self.tree.path("pkg/kernel.py").unlink()
        self.assertIsNone(w.poll(accept))
        self.tree.write("pkg/kernel.py", GOOD, age=-1)
        self.tree.now += 1.0
        self.assertIsNone(w.poll(accept))
        self.tree.now += 1.0
        self.assertEqual(["pkg/kernel.py"], w.poll(accept))

    def test_a_file_that_keeps_changing_never_reloads(self):
        w = self.tree.watcher()
        for _ in range(10):
            self.tree.now += 2.0
            self.tree.write("pkg/kernel.py", f"V = {self.tree.now}\n")
            self.assertIsNone(w.poll(accept))

    def test_a_reverted_change_is_no_change(self):
        w = self.tree.watcher()
        before = os.stat(self.tree.path("pkg/kernel.py")).st_mtime
        self.tree.write("pkg/kernel.py", "VALUE = 2\n", age=5)
        self.tree.write("pkg/kernel.py", GOOD)
        os.utime(self.tree.path("pkg/kernel.py"), (before, before))
        self.assertEqual((None, None), self.tree.settle(w))

    def test_check_gets_the_changed_files_still_present(self):
        w = self.tree.watcher()
        self.tree.write("pkg/kernel.py", "VALUE = 2\n", age=5)
        self.tree.path("pkg/plugins/bluetooth.py").unlink()
        seen = []
        self.tree.settle(w, lambda files: seen.append(files))
        self.assertEqual([[str(self.tree.path("pkg/kernel.py"))]], seen)

    def test_a_refusal_is_journaled_once_per_state(self):
        w = self.tree.watcher()
        self.tree.write("pkg/kernel.py", BAD, age=5)
        checks = []

        def refuse(files):
            checks.append(files)
            return "no"

        for _ in range(4):
            self.assertIsNone(w.poll(refuse))
            self.tree.now += 1.0
        self.assertEqual(1, len(checks))
        self.assertEqual(1, self.journal.getvalue().count("refused"))
        self.tree.write("pkg/kernel.py", "VALUE = 3\n", age=5)
        self.assertEqual((None, ["pkg/kernel.py"]), self.tree.settle(w))


class CompileTest(unittest.TestCase):
    def setUp(self):
        self.tree = Tree(self)

    def test_good_files_compile_and_nothing_is_written(self):
        files = [self.tree.path("pkg/kernel.py")]
        self.assertEqual([], H.compile_errors(files))
        self.assertEqual(
            [], list((self.tree.pkg / "__pycache__").iterdir())
        )

    def test_a_syntax_error_names_the_file_and_line(self):
        bad = self.tree.write("pkg/kernel.py", "x = 1\n" + BAD)
        [(path, msg)] = H.compile_errors([bad])
        self.assertEqual(bad, path)
        self.assertIn("line 2", msg)

    def test_a_null_byte_is_an_error_not_a_crash(self):
        bad = self.tree.path("pkg/kernel.py")
        bad.write_bytes(b"x = 1\x00\n")
        self.assertEqual(1, len(H.compile_errors([bad])))

    def test_a_vanished_file_is_skipped(self):
        self.assertEqual(
            [], H.compile_errors([self.tree.path("pkg/gone.py")])
        )


class ReloaderTest(unittest.TestCase):
    def setUp(self):
        self.tree = Tree(self)
        self.journal = io.StringIO()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(contextlib.redirect_stderr(self.journal))
        self.clock = [0.0]
        self.execs = []
        self.preflights = []
        # reexec() ignores SIGHUP and marks the environment before its
        # (fake) exec: both are put back.
        self.addCleanup(
            signal.signal, signal.SIGHUP, signal.getsignal(signal.SIGHUP)
        )
        self.addCleanup(os.environ.pop, H.RELOADED_ENV, None)

    def reloader(self, watcher="default", preflight=None, **kwargs):
        if watcher == "default":
            watcher = self.tree.watcher(clock=lambda: self.clock[0])

        def fake_preflight():
            self.preflights.append(1)
            return preflight

        kwargs.setdefault(
            "execv", lambda path, argv: self.execs.append((path, argv))
        )
        return H.Reloader(
            watcher,
            preflight=fake_preflight,
            command=(["/venv/bin/python", "-X", "dev"], ["deck", "--x"]),
            clock=lambda: self.clock[0],
            poll_sec=2.0,
            **kwargs,
        )

    def test_a_settled_change_that_compiles_is_due(self):
        r = self.reloader()
        self.tree.write("pkg/kernel.py", "VALUE = 2\n", age=5)
        self.assertIsNone(r.due())
        self.clock[0] = 2.0
        self.assertEqual("source changed: pkg/kernel.py", r.due())
        self.assertEqual([1], self.preflights)

    def test_the_files_are_polled_every_poll_sec(self):
        r = self.reloader()
        self.assertIsNone(r.due())
        self.tree.write("pkg/kernel.py", "VALUE = 2\n", age=5)
        self.clock[0] = 1.9
        self.assertIsNone(r.due())
        self.clock[0] = 2.0
        self.assertIsNone(r.due(), "first poll that sees the change")
        self.clock[0] = 3.9
        self.assertIsNone(r.due())
        self.clock[0] = 4.0
        self.assertTrue(r.due())

    def test_a_syntax_error_keeps_the_old_code_and_is_journaled_once(self):
        r = self.reloader()
        self.tree.write("pkg/kernel.py", BAD, age=5)
        for i in range(4):
            self.clock[0] = 2.0 * i
            self.assertIsNone(r.due())
        journal = self.journal.getvalue()
        self.assertEqual(1, journal.count("hot reload refused"), journal)
        self.assertIn("pkg/kernel.py: line 1", journal)
        self.assertEqual([], self.preflights, "preflight after a bad file")

    def test_a_failed_preflight_keeps_the_old_code(self):
        r = self.reloader(preflight="preflight exit 1: ImportError: x")
        self.tree.write("pkg/kernel.py", "VALUE = 2\n", age=5)
        self.assertIsNone(r.due())
        self.clock[0] = 2.0
        self.assertIsNone(r.due())
        self.assertEqual([1], self.preflights)
        self.assertIn("ImportError: x", self.journal.getvalue())

    def test_sighup_is_due_at_once_after_a_full_check(self):
        r = self.reloader()
        r.hup = True
        self.assertEqual("SIGHUP", r.due())
        self.assertFalse(r.hup)
        self.assertEqual([1], self.preflights)

    def test_sighup_on_broken_files_keeps_the_old_code(self):
        r = self.reloader()
        self.tree.write("pkg/plugins/bluetooth.py", BAD)
        r.hup = True
        self.assertIsNone(r.due())
        r.hup = True
        self.assertIsNone(r.due())
        journal = self.journal.getvalue()
        self.assertEqual(1, journal.count("SIGHUP: hot reload refused"))
        self.assertIn("same files", journal)

    def test_without_a_watcher_only_sighup_reloads(self):
        r = self.reloader(watcher=None)
        watcher = self.tree.watcher()
        with mock.patch.object(H, "SourceWatcher", lambda: watcher):
            self.tree.write("pkg/kernel.py", "VALUE = 2\n", age=5)
            self.clock[0] = 10.0
            self.assertIsNone(r.due())
            r.hup = True
            self.assertEqual("SIGHUP", r.due())

    def test_install_sighup_sets_the_flag(self):
        r = self.reloader()
        old = signal.getsignal(signal.SIGHUP)
        self.addCleanup(signal.signal, signal.SIGHUP, old)
        r.install_sighup()
        os.kill(os.getpid(), signal.SIGHUP)
        self.assertTrue(r.hup)

    def test_reexec_runs_the_same_interpreter_and_arguments(self):
        at_exec = []
        r = self.reloader(execv=lambda path, argv: at_exec.append(
            (path, argv, signal.getsignal(signal.SIGHUP),
             os.environ.get(H.RELOADED_ENV))
        ))
        r.reexec("SIGHUP")
        self.assertEqual(
            [("/venv/bin/python",
              ["/venv/bin/python", "-X", "dev", "deck", "--x"],
              signal.SIG_IGN, "1")],
            at_exec,
        )
        self.assertIn("SIGHUP, reloading", self.journal.getvalue())

    def test_from_environ_takes_the_reload_mark_out(self):
        environ = {H.RELOADED_ENV: "1"}
        with mock.patch.object(H, "SourceWatcher", lambda: None):
            self.assertTrue(H.Reloader.from_environ(environ).reloaded)
            self.assertEqual({}, environ, "children must not inherit it")
            self.assertFalse(H.Reloader.from_environ(environ).reloaded)

    def test_wait_for_fix_reloads_on_the_next_good_change(self):
        """A reloaded process whose start failed keeps its PID and lock,
        and execs again once a fixed source has settled."""

        def sleep(sec):
            self.clock[0] += sec

        r = self.reloader(sleep=sleep, reloaded=True)
        self.clock[0] = 10.0
        self.tree.write("pkg/kernel.py", "VALUE = 9\n", age=5)
        r.wait_for_fix("Traceback\nNameError: name 'x' is not defined\n")
        self.assertEqual(1, len(self.execs))
        journal = self.journal.getvalue()
        self.assertIn("NameError: name 'x'", journal)
        self.assertIn("waiting for a fixed source", journal)
        self.assertIn("source changed: pkg/kernel.py, reloading", journal)

    def test_wait_for_fix_without_watcher_waits_for_sighup(self):
        polls = []

        def sleep(_sec):
            polls.append(1)
            if len(polls) == 3:
                r.hup = True

        r = self.reloader(watcher=None, sleep=sleep, reloaded=True)
        watcher = self.tree.watcher()
        with mock.patch.object(H, "SourceWatcher", lambda: watcher):
            r.wait_for_fix("Traceback\nboom\n")
        self.assertEqual(3, len(polls))
        self.assertEqual(1, len(self.execs))

    def test_the_preflight_imports_with_list_plugins(self):
        r = self.reloader()
        done = types.SimpleNamespace(returncode=0, stderr="")
        with mock.patch.object(H.subprocess, "run", return_value=done) as run:
            self.assertIsNone(H.Reloader.run_preflight(r))
        self.assertEqual(
            ["/venv/bin/python", "-X", "dev", "deck", "--preflight"],
            run.call_args.args[0],
        )
        done.returncode, done.stderr = 1, "Traceback\nNameError: y\n"
        with mock.patch.object(H.subprocess, "run", return_value=done):
            self.assertEqual(
                "preflight exit 1: NameError: y", H.Reloader.run_preflight(r)
            )

    def test_default_command_keeps_the_interpreter_options(self):
        with mock.patch.object(
            H.sys, "orig_argv", ["python3", "-u", "deck", "--a"], create=True
        ), mock.patch.object(H.sys, "argv", ["deck", "--a"]):
            interp, program = H.default_command()
        self.assertEqual([sys.executable, "-u"], interp)
        self.assertEqual(["deck", "--a"], program)


class EnvTest(unittest.TestCase):
    def test_on_by_default(self):
        self.assertTrue(H.watcher_enabled({}))
        self.assertTrue(H.watcher_enabled({H.ENV_VAR: "1"}))

    def test_off_values(self):
        for value in ("0", "off", "OFF", "false", "no", " 0 "):
            self.assertFalse(H.watcher_enabled({H.ENV_VAR: value}), value)

    def test_from_environ_off_has_no_watcher(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            r = H.Reloader.from_environ({H.ENV_VAR: "0"})
        self.assertIsNone(r.watcher)
        self.assertIn("SIGHUP only", err.getvalue())


class OpenDeck(S.FakeDeck):
    """A deck that stays open until closed, recording its events."""

    def __init__(self, *a):
        super().__init__(*a)
        self.events = []
        self.closed = False

    def open(self):
        self.events.append("open")

    def set_brightness(self, percent):
        self.events.append(f"brightness {percent}")

    def is_open(self):
        return not self.closed

    def reset(self):
        self.events.append("reset")

    def close(self):
        self.closed = True
        self.events.append("close")


class FakeReloader:
    """due() answers `answers` in turn, then None; reexec records."""

    def __init__(self, *answers, on_reexec=None):
        self.answers = list(answers)
        self.reexecs = []
        self.on_reexec = on_reexec

    def due(self):
        return self.answers.pop(0) if self.answers else None

    def reexec(self, reason):
        if self.on_reexec:
            self.on_reexec()
        self.reexecs.append(reason)


class MainReloadTest(unittest.TestCase):
    def setUp(self):
        S.wipe()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.journal = io.StringIO()
        stack.enter_context(contextlib.redirect_stderr(self.journal))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        stack.enter_context(
            mock.patch.object(K, "dbus_mod", mock.Mock(available=bool))
        )
        self.shut = []
        self.kernels = []
        plugin = LoadedPlugin("p", Plugin(
            api=PLUGIN_API, shutdown=lambda ctx: self.shut.append(1),
        ), "user", Path("p.py"))

        def build(d, plugins_off=(), settings=None):
            kernel = K.Kernel(d, [plugin], settings, alerts_path=None)
            self.kernels.append(kernel)
            return kernel

        self.stack = stack
        stack.enter_context(mock.patch.object(app, "build", build))
        stack.enter_context(mock.patch.object(
            app, "read_deck_settings",
            lambda: dict(plugins_off=[], session_refresh_sec=1.0),
        ))
        stack.enter_context(mock.patch.object(render, "set_key", S.recorder()))
        stack.enter_context(mock.patch.object(app, "OPEN_POLL_SEC", 0.001))
        stack.enter_context(mock.patch.object(app, "REPLUG_POLL_SEC", 0.001))

    def test_a_reload_shuts_down_and_resets_before_the_exec(self):
        deck = OpenDeck(4, 2)
        self.stack.enter_context(mock.patch.object(S, "DEVICES", [deck]))
        seen = []
        reloader = FakeReloader(
            None, "source changed: pkg/kernel.py",
            on_reexec=lambda: seen.append(
                (list(deck.events), list(self.shut),
                 self.kernels[0].running)
            ),
        )
        thread = threading.Thread(target=app.main, args=(reloader,))
        thread.start()
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(["source changed: pkg/kernel.py"], reloader.reexecs)
        self.assertEqual(
            [(["open", "reset", "brightness 80", "reset", "close"], [1],
              False)],
            seen,
        )

    def test_a_reload_while_unplugged_waits_for_the_deck(self):
        """The new process needs a deck: the reload happens when one is
        back, before a kernel is built on it, and resets it."""
        first = OpenDeck(4, 2)
        back = OpenDeck(4, 2)
        answers = []

        class Unplug(FakeReloader):
            def due(self):
                answers.append(1)
                if len(answers) == 1:
                    first.closed = True
                    return None
                return "SIGHUP"

        reloader = Unplug()
        manager = mock.Mock()
        manager.return_value.enumerate.side_effect = [[first], [], [back]]
        self.stack.enter_context(
            mock.patch.object(app, "DeviceManager", manager)
        )
        app.main(reloader)
        self.assertEqual(["SIGHUP"], reloader.reexecs)
        self.assertEqual(1, len(self.kernels), "kernel built on the deck back")
        self.assertEqual(
            ["open", "reset", "brightness 80", "reset", "close"], back.events
        )
        self.assertEqual([1], self.shut)

    def test_main_without_a_reloader_never_reloads(self):
        """What the other tests call: app.main() with no argument."""
        deck = OpenDeck(4, 2)
        self.stack.enter_context(mock.patch.object(S, "DEVICES", [deck]))
        stop = threading.Timer(0.05, lambda: setattr(deck, "closed", True))
        with mock.patch.object(app, "_wait_for_deck",
                               side_effect=KeyboardInterrupt):
            stop.start()
            app.main()
        self.assertEqual([1], self.shut)


class MainEntryTest(unittest.TestCase):
    """__main__.main() and preflight(), __main__.py loaded under another
    name so its __main__ block does not run; the lock, the SIGTERM
    handler and the Reloader are doubles."""

    def setUp(self):
        saved = list(sys.path)
        self.addCleanup(sys.path.__setitem__, slice(None), saved)
        spec = importlib.util.spec_from_file_location(
            "erplibre_streamdeck_main_under_test", S.PACKAGE / "__main__.py"
        )
        self.main = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.main)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.stack = stack
        stack.enter_context(
            mock.patch.object(self.main.deck_lock, "acquire_or_exit")
        )
        stack.enter_context(
            mock.patch.object(self.main.deck_lock, "exit_on_sigterm")
        )

    def run_main(self, reloaded, running, error=NameError("x")):
        fake = mock.Mock(reloaded=reloaded, running=running)

        def app_main(reloader):
            reloader.running = running
            raise error

        self.stack.enter_context(mock.patch.object(
            H.Reloader, "from_environ", return_value=fake
        ))
        self.stack.enter_context(mock.patch.object(app, "main", app_main))
        self.main.main()
        return fake

    def test_a_failed_start_after_a_reload_waits_for_a_fix(self):
        fake = self.run_main(reloaded=True, running=False)
        fake.install_sighup.assert_called_once_with()
        [call] = fake.wait_for_fix.call_args_list
        self.assertIn("NameError: x", call.args[0])

    def test_a_start_records_its_version_and_a_stop_removes_it(self):
        """app.main() runs with the record of this process in place;
        main() removes it once app.main() returns."""
        from erplibre_streamdeck import running

        seen = []

        def app_main(reloader):
            seen.append(json.loads(running.running_file().read_text()))

        self.stack.enter_context(mock.patch.object(
            H.Reloader, "from_environ", return_value=mock.Mock()
        ))
        self.stack.enter_context(mock.patch.object(app, "main", app_main))
        self.main.main()
        [data] = seen
        self.assertEqual(os.getpid(), data["pid"])
        self.assertFalse(running.running_file().exists())

    def test_a_reload_whose_import_fails_keeps_the_previous_record(self):
        """The record the code before the reload wrote, under the same
        pid, stays as it was while the process waits for a fix: the new
        code never ran."""
        import erplibre_streamdeck
        from erplibre_streamdeck import running

        previous = {"format": 1, "contract": "0.1", "commit": None,
                    "pid": os.getpid(), "started_at": 1.0}
        path = running.running_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(previous))
        seen = []
        fake = mock.Mock(reloaded=True, running=False)
        fake.wait_for_fix.side_effect = lambda _tb: seen.append(
            json.loads(path.read_text())
        )
        self.stack.enter_context(mock.patch.object(
            H.Reloader, "from_environ", return_value=fake
        ))
        # `from erplibre_streamdeck import app` imports it again.
        self.stack.enter_context(mock.patch.dict(
            sys.modules, {"erplibre_streamdeck.app": None}
        ))
        self.stack.enter_context(mock.patch.object(
            erplibre_streamdeck, "app", None
        ))
        delattr(erplibre_streamdeck, "app")
        self.main.main()
        [call] = fake.wait_for_fix.call_args_list
        self.assertIn("ModuleNotFoundError", call.args[0])
        self.assertEqual([previous], seen)

    def test_a_failed_start_without_a_reload_exits_as_before(self):
        with self.assertRaises(NameError):
            self.run_main(reloaded=False, running=False)

    def test_a_failure_once_running_exits_as_before(self):
        with self.assertRaises(NameError):
            self.run_main(reloaded=True, running=True)

    def test_preflight_imports_every_module_but_the_plugins(self):
        """What compile() cannot see, a bad import or a module-level
        NameError, fails the preflight in any module a start imports,
        home and hot_reload included; plugins go through the loader,
        which leaves an off plugin unimported."""
        imported = []
        loads = []
        self.stack.enter_context(mock.patch(
            "importlib.import_module", side_effect=imported.append
        ))
        self.stack.enter_context(mock.patch.object(
            app, "read_deck_settings",
            lambda: dict(plugins_off=["bluetooth"], session_refresh_sec=1),
        ))
        from erplibre_streamdeck import loader

        self.stack.enter_context(mock.patch.object(
            loader, "load", lambda off: loads.append(off)
        ))
        self.assertEqual(0, self.main.preflight())
        for name in ("erplibre_streamdeck", "erplibre_streamdeck.home",
                     "erplibre_streamdeck.hot_reload",
                     "erplibre_streamdeck.kernel",
                     "erplibre_streamdeck.ui.pager"):
            self.assertIn(name, imported)
        self.assertFalse(
            [n for n in imported if "plugins" in n or "__main__" in n],
            imported,
        )
        self.assertEqual([["bluetooth"]], loads)

    def test_preflight_fails_on_an_import_error(self):
        def import_module(name):
            if name == "erplibre_streamdeck.home":
                raise ModuleNotFoundError("No module named 'nope'")

        self.stack.enter_context(mock.patch(
            "importlib.import_module", side_effect=import_module
        ))
        with self.assertRaises(ModuleNotFoundError):
            self.main.preflight()


class EntryPointTest(unittest.TestCase):
    """SIGHUP is the unit's ExecReload: both deck programs answer it
    instead of dying of the signal's default action."""

    @staticmethod
    def main_block(name):
        tree = ast.parse((S.DECK_DIR / name).read_text(encoding="utf-8"))
        return [
            n for n in tree.body
            if isinstance(n, ast.If) and "__name__" in ast.unparse(n.test)
        ][-1]

    def test_the_tiler_installs_the_sighup_reload(self):
        source = (S.PACKAGE / "__main__.py").read_text(encoding="utf-8")
        self.assertIn("reloader.install_sighup()", source)
        self.assertIn("app.main(reloader)", source)

    def test_the_controller_survives_sighup(self):
        block = ast.unparse(self.main_block("erplibre_controller.py"))
        self.assertIn("signal.signal(signal.SIGHUP, _sighup)", block)


if __name__ == "__main__":
    unittest.main()
