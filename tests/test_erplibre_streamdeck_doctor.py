#!/usr/bin/env python3
# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The alert book, the kernel's recording of failures, ERPLibre's doctor
as the deck runs it, and the doctor and Surveillance plugins.

Nothing reaches the host: D-Bus, systemctl, the doctor and the
terminals answer from FakeProcesses or from doubles, and the files land
in temporary directories or in the harness's sandbox."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import streamdeck_stubs as S  # noqa: E402
import test_erplibre_streamdeck_pages as P  # noqa: E402

S.install()
from erplibre_streamdeck import alerts, doctor_client  # noqa: E402
from erplibre_streamdeck import kernel as K  # noqa: E402
from erplibre_streamdeck import probe_log  # noqa: E402
from erplibre_streamdeck.dbus import Reply  # noqa: E402
from erplibre_streamdeck.plugin import (  # noqa: E402
    PLUGIN_API, LoadedPlugin, Page, Plugin,
)
from erplibre_streamdeck.plugins import doctor, surveillance  # noqa: E402
from erplibre_streamdeck.ui import i18n, render  # noqa: E402


class Clock:
    def __init__(self, now=1_800_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


# ------------------------------------------------------------- alert book


class AlertBookTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.book = alerts.AlertBook(None, clock=self.clock)

    def test_a_problem_opens_once_and_resolves(self):
        self.assertTrue(self.book.report("demo_a", "broken", "first",
                                         group="tools"))
        self.clock.now += 5
        self.assertFalse(self.book.report("demo_a", "broken", "reworded"))
        self.assertEqual("reworded", self.book.open["demo_a"]["message"])
        self.assertEqual("tools", self.book.open["demo_a"]["group"])
        self.assertTrue(self.book.report("demo_a", "degraded", "less"))
        self.assertTrue(self.book.report("demo_a", "ok"))
        self.assertFalse(self.book.report("demo_a", "ok"))
        snap = self.book.snapshot()
        self.assertEqual({}, snap["open"])
        self.assertEqual(
            ["ok", "degraded", "broken"],
            [e["severity"] for e in snap["history"]],
        )
        self.assertEqual({"tools"}, {e["probe_id"] for e in snap["history"]})

    def test_each_message_writes_each_reason(self):
        self.book.report("plugin.demo", "degraded", "one", each_message=True)
        self.book.report("plugin.demo", "degraded", "two", each_message=True)
        self.book.report("plugin.demo", "degraded", "two", each_message=True)
        self.assertEqual(2, len(self.book.history))

    def test_a_hold_closes_without_an_entry(self):
        self.book.report("plugin.demo", "degraded", "x", hold=60)
        self.clock.now += 59
        self.assertIn("plugin.demo", self.book.snapshot()["open"])
        self.clock.now += 1
        self.assertEqual({}, self.book.snapshot()["open"])
        self.assertEqual(1, len(self.book.history))

    def test_probe_reports_mark_their_group_probed(self):
        self.book.report("demo_a", "ok", group="service", source="probe")
        self.assertEqual({"service": self.clock.now}, self.book.probed)

    def test_a_first_probe_of_a_group_is_a_change(self):
        before = self.book.revision
        self.book.report("demo_a", "ok", group="service", source="probe")
        self.assertEqual(before + 1, self.book.revision)
        self.book.report("demo_a", "ok", group="service", source="probe")
        self.assertEqual(before + 1, self.book.revision)

    def test_a_history_entry_keeps_the_end_of_a_long_detail(self):
        detail = "head" + "x" * alerts.DETAIL_MAX + "LastError"
        self.book.report("demo_a", "broken", "m", detail)
        kept = self.book.history[-1]["detail"]
        self.assertEqual(alerts.HISTORY_DETAIL_MAX, len(kept))
        self.assertTrue(kept.endswith("LastError"))

    def test_report_holds_the_book_lock(self):
        # The kernel reaches the book without its own lock from the loop
        # thread: the book's lock keeps a render's snapshot consistent.
        import threading

        held = []

        def probe_lock():
            got = self.book._lock.acquire(blocking=False)
            if got:
                self.book._lock.release()
            held.append(not got)

        real = self.book._append

        def append(*args):
            t = threading.Thread(target=probe_lock)
            t.start()
            t.join()
            return real(*args)

        with mock.patch.object(self.book, "_append", append):
            self.book.report("demo_a", "broken")
        self.assertEqual([True], held)

    def test_flush_writes_at_most_every_save_min_sec(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("time.monotonic") as mono:
            mono.return_value = 100.0
            path = Path(tmp) / "alerts.json"
            book = alerts.AlertBook(path, clock=self.clock)
            book.flush()
            self.assertFalse(path.exists())  # nothing new
            book.report("demo_a", "broken")
            book.flush()
            self.assertEqual(1, len(alerts.AlertBook(path).history))
            book.report("demo_b", "broken")
            mono.return_value += alerts.SAVE_MIN_SEC - 1
            book.flush()
            self.assertEqual(1, len(alerts.AlertBook(path).history))
            mono.return_value += 1
            book.flush()
            self.assertEqual(2, len(alerts.AlertBook(path).history))

    def test_bad_ids_and_severities_raise(self):
        for args in (("Bad Id", "broken"), ("demo", "fatal"),
                     ("demo", "broken", "", "", "No Group")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.book.report(*args)

    def test_the_history_survives_a_restart_and_stays_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "alerts.json"
            book = alerts.AlertBook(path, clock=self.clock)
            for i in range(alerts.HISTORY_MAX + 5):
                book.report(f"demo_{i}", "broken", f"m{i}")
            self.assertFalse(path.exists())  # written by flush() only
            book.flush(force=True)
            again = alerts.AlertBook(path, clock=self.clock)
            self.assertEqual(alerts.HISTORY_MAX, len(again.history))
            self.assertEqual("m5", again.history[0]["message"])
            self.assertEqual({}, again.open)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(alerts.FORMAT, data["format"])

    def test_an_unreadable_file_starts_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "alerts.json"
            for text in ("not json", "[]", '{"format": 9, "entries": []}',
                         '{"format": 1, "entries": [{"time": "x"}, 3]}'):
                path.write_text(text, encoding="utf-8")
                with self.subTest(text=text):
                    self.assertEqual(
                        0, len(alerts.AlertBook(path).history)
                    )

    def test_a_failed_write_is_journaled_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "file"
            blocker.write_text("", encoding="utf-8")
            book = alerts.AlertBook(blocker / "alerts.json", self.clock)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                book.report("demo_a", "broken")
                book.flush(force=True)
                book.report("demo_b", "broken")
                book.flush(force=True)
            self.assertEqual(1, err.getvalue().count("not written"))
            self.assertEqual(2, len(book.history))


# ----------------------------------------------------------------- kernel


class FakeDbus:
    def __init__(self, ok=True):
        self.ok = ok
        self.checks = 0

    def available(self):
        self.checks += 1
        return self.ok


class KernelAlertsTest(unittest.TestCase):
    def setUp(self):
        self.clock = S.FakeClock()
        self.journal = io.StringIO()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(
            mock.patch("time.monotonic", self.clock.monotonic)
        )
        stack.enter_context(mock.patch("time.time", self.clock.time))
        stack.enter_context(
            mock.patch.object(render, "set_key", S.recorder())
        )
        stack.enter_context(contextlib.redirect_stderr(self.journal))
        self.dbus = FakeDbus()

    def kernel(self, **page_kw):
        kw = dict(keys=None, render=lambda ctx: None,
                  handle=lambda ctx, key: None)
        kw.update(page_kw)
        plugin = Plugin(api=PLUGIN_API, pages=[Page("pg", **kw)])
        lp = LoadedPlugin("p", plugin, "repo", Path("p.py"))
        with mock.patch.object(K, "dbus_mod", self.dbus):
            return K.Kernel(S.FakeDeck(5, 3), [lp], alerts_path=None)

    def test_a_flash_with_a_reason_is_an_alert_of_its_plugin(self):
        k = self.kernel()
        ctx = k.ctx("p")
        ctx.flash(False)
        self.assertEqual({}, ctx.alerts()["open"])
        ctx.flash(False, "demo failure")
        problem = ctx.alerts()["open"]["plugin.p"]
        self.assertEqual(
            ("degraded", "plugin.p", "demo failure", "p"),
            (problem["severity"], problem["group"], problem["message"],
             problem["plugin"]),
        )

    def test_an_exception_is_a_broken_alert(self):
        def boom(ctx, key):
            raise RuntimeError("demo")

        k = self.kernel(handle=boom)
        k.goto("pg")
        k.handle_key(3, True)
        problem = k.alerts.snapshot()["open"]["plugin.p"]
        self.assertEqual("broken", problem["severity"])
        self.assertIn("RuntimeError('demo')", problem["message"])
        self.assertIn("Traceback", problem["detail"])

    def test_report_opens_and_resolves_by_id(self):
        k = self.kernel()
        ctx = k.ctx("p")
        self.assertTrue(ctx.report("tracker_absent", "broken", "gone",
                                   group="tracker"))
        self.assertFalse(ctx.report("tracker_absent", "broken", "gone"))
        self.assertTrue(ctx.report("tracker_absent", "ok"))
        with self.assertRaises(ValueError):
            ctx.report("tracker absent", "broken")

    def held(self, k):
        k.ctx("p").flash(
            False, "Error: GDBus.Error: UnknownMethod: Object does not exist"
        )
        self.assertEqual({}, k.alerts.snapshot()["open"])

    def test_a_dbus_failure_within_the_grace_delay_is_dropped(self):
        k = self.kernel()
        self.held(k)
        self.clock.advance(K.DBUS_GRACE_SEC - 1)
        k.step(self.clock.now)
        self.assertEqual(1, self.dbus.checks)  # the one at start
        self.clock.advance(1)
        k.step(self.clock.now)
        self.assertEqual(2, self.dbus.checks)
        self.assertEqual({}, k.alerts.snapshot()["open"])
        self.assertIn("grace delay, not recorded", self.journal.getvalue())

    def test_a_dbus_failure_still_there_after_the_delay_is_recorded(self):
        k = self.kernel()
        self.held(k)
        self.dbus.ok = False
        self.clock.advance(K.DBUS_GRACE_SEC)
        k.step(self.clock.now)  # the ERR flash ends this pass
        k.step(self.clock.now)
        self.assertIn("plugin.p", k.alerts.snapshot()["open"])
        self.assertFalse(k.dbus_ok)

    def test_a_missing_method_is_recorded_at_once(self):
        # The object is there and lacks the method: a contract mismatch,
        # not a hot reload.
        k = self.kernel()
        k.ctx("p").flash(
            False, "Error: GDBus.Error:org.freedesktop.DBus.Error."
            "UnknownMethod: No such method “Demo”"
        )
        self.assertIn("plugin.p", k.alerts.snapshot()["open"])

    def test_the_object_gone_is_held_in_the_shell_s_locale(self):
        # The Shell answers in its own locale; the message quotes the
        # extension's object path or interface name in any language.
        for message in (
            f"L’objet n’existe pas à l’emplacement « {K.dbus_mod.PATH} »",
            f"L’interface « {K.dbus_mod.IFACE} » n’existe pas",
        ):
            with self.subTest(message=message):
                k = self.kernel()
                k.ctx("p").flash(
                    False, "Error: GDBus.Error:org.freedesktop.DBus.Error."
                    f"UnknownMethod: {message}"
                )
                self.assertEqual({}, k.alerts.snapshot()["open"])

    def test_a_missing_method_in_another_locale_is_recorded_at_once(self):
        k = self.kernel()
        k.ctx("p").flash(
            False, "Error: GDBus.Error:org.freedesktop.DBus.Error."
            "UnknownMethod: La méthode « Demo » n’existe pas"
        )
        self.assertIn("plugin.p", k.alerts.snapshot()["open"])

    def test_a_failure_without_grace_is_recorded_at_once(self):
        k = self.kernel()
        k.ctx("p").flash(False, "Error: Timeout was reached", grace=False)
        self.assertIn("plugin.p", k.alerts.snapshot()["open"])

    def test_a_poll_read_that_raises_is_recorded_without_the_lock(self):
        from erplibre_streamdeck.plugin import Poll

        def read():
            raise ValueError("demo parse")

        plugin = Plugin(api=PLUGIN_API, polls=[
            Poll(1.0, lambda ctx: True, read, lambda ctx, d: False)
        ])
        lp = LoadedPlugin("p", plugin, "repo", Path("p.py"))
        with mock.patch.object(K, "dbus_mod", self.dbus):
            k = K.Kernel(S.FakeDeck(5, 3), [lp], alerts_path=None)
        k.step(self.clock.now)
        self.assertFalse(k.lock.locked())
        self.assertIn("plugin.p", k.alerts.snapshot()["open"])

    def test_the_book_lives_in_the_state_dir_by_default(self):
        with mock.patch.object(K, "dbus_mod", self.dbus):
            k = K.Kernel(S.FakeDeck(5, 3), [])
        self.assertEqual(
            S.STATE / "erplibre-home" / K.ALERTS_FILE, k.alerts.path
        )


# ---------------------------------------------------------- doctor client


def problem(pid="demo_problem", **kw):
    raw = {"id": pid, "group": "tools", "severity": "broken",
           "source": "probe", "title": "Demo", "detail": "",
           "probe_ok": False, "repairs": []}
    raw.update(kw)
    return raw


class DoctorClientTest(unittest.TestCase):
    def test_the_report_is_normalised(self):
        text = json.dumps({"version": 1, "root": "/r", "problems": [
            problem(severity="fatal", probe_ok="yes", repairs=[
                {"id": "fix_it", "kind": "terminal", "command": "true",
                 "sudo": True},
                {"id": "bad", "kind": "run_anything"},
                {"id": "Bad Id", "kind": "manual"},
            ]),
            problem(pid="Not An Id"),
            "not a problem",
        ]})
        report, error = doctor_client.parse_report(text)
        self.assertIsNone(error)
        (p,) = report["problems"]
        self.assertEqual(("broken", None), (p["severity"], p["probe_ok"]))
        self.assertEqual(["fix_it"], [r["id"] for r in p["repairs"]])
        self.assertTrue(p["repairs"][0]["sudo"])

    def test_another_version_is_refused(self):
        for text in ("{}", "[]", "nope", '{"version": 2, "problems": []}'):
            with self.subTest(text=text):
                report, error = doctor_client.parse_report(text)
                self.assertIsNone(report)
                self.assertTrue(error)

    def test_locate_needs_the_doctor_and_its_interpreter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(doctor_client.locate(None))
            self.assertIsNone(doctor_client.locate(root))
            script = root.joinpath(*doctor_client.DOCTOR_REL)
            script.parent.mkdir(parents=True)
            script.write_text("", encoding="utf-8")
            python = root.joinpath(*doctor_client.PYTHON_REL)
            python.parent.mkdir(parents=True)
            python.write_text("", encoding="utf-8")
            self.assertIsNone(doctor_client.locate(root))
            python.chmod(0o755)
            found = doctor_client.locate(root)
            self.assertEqual(
                [str(python), str(script), "--json"], found.argv("--json")
            )

    def test_repair_command_refuses_pkexec_and_failures(self):
        doc = doctor_client.Doctor("/demo/root")
        for out, code, expected in (
            ("sudo apt-get install demo\n", 0, "sudo apt-get install demo"),
            ("pkexec demo\n", 0, None),
            ("", 2, None),
        ):
            done = subprocess.CompletedProcess([], code, out, "refused")
            with self.subTest(out=out), \
                    mock.patch("subprocess.run", return_value=done) as run:
                command, _ = doctor_client.repair_command(doc, "demo")
                self.assertEqual(expected, command)
                self.assertEqual("/demo/root", run.call_args.kwargs["cwd"])

    def test_the_terminals_start_with_ptyxis(self):
        argv = ["py", "doctor.py", "--run-repair", "demo"]
        found = doctor_client.terminal_candidates("/demo/root", argv)
        self.assertEqual(
            ["ptyxis", "gnome-terminal", "kgx", "xterm"],
            [c[0] for c in found],
        )
        self.assertEqual(argv, found[0][-4:])
        with mock.patch("shutil.which",
                        lambda n: "/x" if n == "kgx" else None), \
                mock.patch("subprocess.Popen") as popen:
            self.assertEqual(
                "kgx", doctor_client.open_terminal(found, "/demo/root")
            )
        self.assertEqual("kgx", popen.call_args.args[0][0])
        self.assertTrue(popen.call_args.kwargs["start_new_session"])


# --------------------------------------------------------- doctor repairs


class RecordingDbus:
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def call(self, method, *args, timeout=3):
        self.calls.append(("call", method) + args)
        return self.answer

    def shell_call(self, method, *args, timeout=3):
        self.calls.append(("shell", method, timeout) + args)
        return self.answer


class RunRepairTest(unittest.TestCase):
    def run_repair(self, repair, answer=Reply(0, "(true,)")):
        bus = RecordingDbus(answer)
        logs = []
        ok, message = doctor.run_repair(
            repair, doctor_client.Doctor("/demo/root"), bus, logs.append
        )
        return ok, message, bus.calls, logs

    def test_install_asks_gnome_with_a_long_timeout(self):
        repair = {"id": "tracker_install", "kind": "dbus_install_extension",
                  "uuid": P.TRACKER_UUID}
        ok, _, calls, _ = self.run_repair(
            repair, Reply(0, "('successful',)")
        )
        self.assertTrue(ok)
        self.assertEqual(
            [("shell", "InstallRemoteExtension", doctor.INSTALL_TIMEOUT,
              P.TRACKER_UUID)],
            calls,
        )
        ok, *_ = self.run_repair(repair, Reply(0, "('cancelled',)"))
        self.assertFalse(ok)

    def test_a_bad_uuid_calls_nothing(self):
        repair = {"id": "x", "kind": "gnome_extension_enable",
                  "uuid": "demo; rm -rf"}
        ok, _, calls, _ = self.run_repair(repair)
        self.assertFalse(ok)
        self.assertEqual([], calls)

    def test_the_extension_methods(self):
        for kind, method, answer in (
            ("extension_hot_exit", "HotExit", "(true,)"),
            ("extension_reload", "HotReload", "('demo@example.org',)"),
        ):
            with self.subTest(kind=kind):
                ok, _, calls, _ = self.run_repair(
                    {"id": kind, "kind": kind}, Reply(0, answer)
                )
                self.assertTrue(ok)
                self.assertEqual([("call", method)], calls)

    def test_a_reload_answering_empty_failed(self):
        # HotReload answers '' when the reload threw in the Shell.
        ok, message, _, _ = self.run_repair(
            {"id": "extension_reload", "kind": "extension_reload"},
            Reply(0, "('',)"),
        )
        self.assertFalse(ok)
        self.assertEqual("HotReload failed", message)

    def test_systemctl_runs_only_allowed_verbs(self):
        done = subprocess.CompletedProcess([], 0, "", "")
        for argv, runs in (
            ([["reset-failed", "demo.service"], ["start", "demo.service"]],
             2),
            ([["stop", "demo.service"]], 0),
            ([["start", "demo.service; reboot"]], 0),
            ([["start", "demo.service"], ["poweroff"]], 0),
        ):
            with self.subTest(argv=argv), \
                    mock.patch("subprocess.run", return_value=done) as run:
                ok, *_ = self.run_repair(
                    {"id": "unit", "kind": "systemctl_user", "argv": argv}
                )
                self.assertEqual(bool(runs), ok)
                self.assertEqual(runs, run.call_count)
                for call in run.call_args_list:
                    self.assertEqual(
                        ["systemctl", "--user"], call.args[0][:2]
                    )

    def test_a_terminal_repair_asks_the_doctor_then_opens_a_terminal(self):
        done = subprocess.CompletedProcess([], 0, "sudo demo install\n", "")
        with mock.patch("subprocess.run", return_value=done) as run, \
                mock.patch("shutil.which", lambda n: "/x"), \
                mock.patch("subprocess.Popen") as popen:
            ok, message, _, logs = self.run_repair(
                {"id": "install_demo", "kind": "terminal"}
            )
        self.assertEqual((True, "ptyxis"), (ok, message))
        self.assertEqual(
            ["--repair-command", "install_demo"], run.call_args.args[0][2:]
        )
        argv = popen.call_args.args[0]
        self.assertEqual("ptyxis", argv[0])
        self.assertEqual(["--run-repair", "install_demo"], argv[-2:])
        self.assertNotIn("pkexec", " ".join(argv))
        self.assertIn("sudo demo install", logs[0])

    def test_manual_runs_nothing(self):
        ok, _, calls, _ = self.run_repair({"id": "relogin", "kind": "manual"})
        self.assertFalse(ok)
        self.assertEqual([], calls)


# ------------------------------------------------------ plugins in harness


def problems_shown(h):
    return [f[1] for f in h.deck.rendering() if f and f[1]]


class DoctorPluginTest(unittest.TestCase):
    def start(self, world=P.doctor_world, cols=5, rows=3):
        h = S.Harness(S.PackageTarget(), cols, rows)
        h.__enter__()
        self.addCleanup(h.__exit__, None, None, None)
        world(h)
        h.boot()
        return h

    def probe(self, h, report=None):
        if report is not None:
            h.proc.answer(f"{P.DOCTOR_CMD} --json", json.dumps(report))
        h.loop(1)
        h.run_threads()

    def test_home_shows_no_doctor_tile(self):
        h = self.start()
        self.probe(h)
        h.target.render()
        self.assertFalse(
            [t for t in problems_shown(h) if t.startswith("DOCTOR")]
        )
        self.assertFalse(h.target.has_page("doctor"))
        self.assertEqual([], h.target.kernel.ctx("doctor").fixture_keys)

    def dbus_report(self, missing):
        report = P.doctor_report()
        report["problems"].append(P.doctor_problem(
            "extension_dbus_missing", "extension", "broken", missing,
            [{"id": "extension_reload", "kind": "extension_reload",
              "label": "Reload", "command": "", "sudo": False}],
        ))
        return report

    def test_a_dbus_problem_opens_only_on_a_second_probe(self):
        h = self.start()
        ctx = h.target.kernel.ctx("doctor")
        doctor.publish(ctx, self.dbus_report(False))
        self.assertNotIn("extension_dbus_missing", ctx.alerts()["open"])
        st = ctx.state()
        self.assertLessEqual(st.next_probe,
                             time.monotonic() + doctor.DBUS_GRACE_SEC)
        # The hot reload ended: nothing was ever recorded.
        h.wait(doctor.DBUS_GRACE_SEC)
        doctor.publish(ctx, self.dbus_report(True))
        doctor.publish(ctx, self.dbus_report(False))
        self.assertNotIn("extension_dbus_missing", ctx.alerts()["open"])
        self.assertFalse([e for e in ctx.alerts()["history"]
                          if e["problem_id"] == "extension_dbus_missing"])
        # Still missing DBUS_GRACE_SEC later: it opens.
        h.wait(doctor.DBUS_GRACE_SEC)
        doctor.publish(ctx, self.dbus_report(False))
        self.assertIn("extension_dbus_missing", ctx.alerts()["open"])

    def test_a_problem_no_longer_probed_is_resolved(self):
        h = self.start()
        ctx = h.target.kernel.ctx("doctor")
        doctor.publish(ctx, P.doctor_report())
        ctx.report("tracker_api_changed", "broken", "demo", group="tracker")
        self.assertIn("service_other_checkout", ctx.alerts()["open"])
        # Not probed any more (probe_ok None): the probe's problem
        # closes, the one a plugin reported stays.
        doctor.publish(ctx, P.doctor_report(service=None))
        opened = ctx.alerts()["open"]
        self.assertNotIn("service_other_checkout", opened)
        self.assertIn("tracker_absent", opened)
        self.assertIn("tracker_api_changed", opened)

    def test_the_probe_runs_every_minute(self):
        h = self.start()
        self.probe(h)
        h.wait(doctor.PROBE_SEC - 1)
        h.loop(1)
        self.assertEqual([], S.FakeThread.queue)
        h.wait(1)
        h.loop(1)
        self.assertEqual(1, len(S.FakeThread.queue))

    def test_without_the_doctor_nothing_runs(self):
        h = self.start(P.empty_world)
        h.loop(3)
        self.assertEqual([], S.FakeThread.queue)
        self.assertIn("no ERPLibre doctor", h.journal.getvalue())

    def confirm(self, h, label, group="TRACKER\n1"):
        self.probe(h)
        h.target.goto("surveillance")
        h.press(P.face_key(h, group))
        self.assertEqual("surveillance_group", h.target.page())
        h.press(P.face_key(h, label))
        self.assertEqual("doctor_confirm", h.target.page())

    def test_an_install_that_needs_a_new_session_shows_relogin(self):
        h = self.start()
        h.proc.answer("gdbus-shell InstallRemoteExtension",
                      S.gvariant_string("successful"))
        self.confirm(h, "NO\nTRACKER")
        P.tap_job(h, P.face_key(h, "OK\nTRACKER"))
        self.assertEqual("surveillance_group", h.target.page())
        key = P.face_key(h, "RELOGIN")
        self.assertEqual("d77800", h.deck.screen[key][0])
        self.assertEqual({"tracker_absent"},
                         h.target.kernel.state("doctor").relogin)

    def test_a_terminal_repair_opens_the_doctor_in_a_terminal(self):
        h = self.start()
        h.proc.answer(f"{P.DOCTOR_CMD} --repair-command suggested_extensions",
                      "sudo -v && echo demo\n")
        self.confirm(h, "NO\nTRACKER")
        P.tap_job(h, P.face_key(h, "OK\nALL EXT"))
        popens = [c for c in h.steps[-2]["effects"] if c.startswith("popen")]
        self.assertEqual(1, len(popens))
        argv = json.loads(popens[0][len("popen "):])
        self.assertEqual("gnome-terminal", argv[0])
        self.assertEqual(
            ["--working-directory", "<REPO>", "--",
             "<REPO>/.venv.erplibre/bin/python",
             "<REPO>/script/todo/erplibre_home_doctor.py",
             "--run-repair", "suggested_extensions"],
            argv[1:],
        )
        # The probes then come every FAST_PROBE_SEC; the pass that ends
        # the OK flash runs no poll.
        h.wait(doctor.FAST_PROBE_SEC)
        h.loop(2)
        self.assertEqual(1, len(S.FakeThread.queue))
        h.check_clean(self)

    def test_a_refused_terminal_repair_flashes_err(self):
        h = self.start()
        h.proc.answer(f"{P.DOCTOR_CMD} --repair-command suggested_extensions",
                      returncode=2)
        self.confirm(h, "NO\nTRACKER")
        key = P.face_key(h, "OK\nALL EXT")
        h.press(key)
        h.run_threads()
        h.loop(1)
        self.assertEqual("ERR", h.deck.screen[key][1])
        self.assertFalse([c for c in h.proc.calls if c.startswith("popen")])
        self.assertIn("plugin.doctor", h.target.kernel.alerts.open)

    def test_the_cause_key_opens_the_problem_log(self):
        h = self.start()
        self.confirm(h, "NO\nTRACKER")
        P.tap_job(h, 1)
        (call,) = [c for c in h.steps[-2]["effects"]
                   if c.startswith("gdbus ShowProbeLog")]
        payload = json.loads(call.split(" ", 3)[3][1:-1])
        self.assertEqual("broken", payload["state"])
        self.assertIn("sudo -v && echo demo",
                      payload["entries"][0]["detail"])


class SurveillanceGroupTest(unittest.TestCase):
    """The page of one probe group: SHOW, its open problems, and the
    doctor's confirmation page they open."""

    def start(self, world=P.doctor_world, cols=5, rows=3):
        h = S.Harness(S.PackageTarget(), cols, rows)
        h.__enter__()
        self.addCleanup(h.__exit__, None, None, None)
        world(h)
        h.boot()
        return h

    def group(self, h, label):
        h.target.goto("surveillance")
        h.press(P.more_until(h, label))
        self.assertEqual("surveillance_group", h.target.page())

    def probe(self, h):
        h.loop(1)
        h.run_threads()

    def test_the_group_lists_its_open_problems(self):
        h = self.start()
        self.probe(h)
        h.target.kernel.ctx("timers").report(
            "tracker_api_changed", "broken", "demo", group="tracker"
        )
        self.group(h, "TRACKER\n2")
        self.assertEqual("SHOW\nTRACKER", h.deck.screen[1][1])
        self.assertEqual(
            ["BACK", "SHOW\nTRACKER", "NO\nTRACKER", "TRACKER\nAPI?"],
            problems_shown(h),
        )

    def test_more_pages_through_the_problems(self):
        h = self.start(P.empty_world, cols=3, rows=2)
        ctx = h.target.kernel.ctx("timers")
        for i in range(5):
            ctx.report(f"demo_{i}", "degraded", "m", group="tools")
        self.group(h, "TOOLS\n5")
        self.assertEqual("MORE\n1/2", h.deck.screen[5][1])
        self.assertEqual(["DEMO\n0", "DEMO\n1", "DEMO\n2"],
                         [h.deck.screen[k][1] for k in (2, 3, 4)])
        h.press(5)
        self.assertEqual(["DEMO\n3", "DEMO\n4", "MORE\n2/2"],
                         [h.deck.screen[k][1] for k in (2, 3, 5)])
        h.press(5)
        self.assertEqual("DEMO\n0", h.deck.screen[2][1])

    def test_a_press_acts_on_the_problem_the_key_showed(self):
        h = self.start()
        self.probe(h)
        ctx = h.target.kernel.ctx("timers")
        ctx.report("tracker_api_changed", "broken", "demo", group="tracker")
        self.group(h, "TRACKER\n2")
        self.assertEqual("NO\nTRACKER", h.deck.screen[2][1])
        # The book changes before the page redraws: the problem key 2
        # showed closes, the next one would take its place.
        ctx.report("tracker_absent", "ok", source="probe")
        h.press(2)
        self.assertEqual("surveillance_group", h.target.page())
        self.assertEqual("ERR", h.deck.screen[2][1])
        self.assertFalse([c for c in h.proc.calls
                          if c.startswith("gdbus ShowProbeLog")])
        self.assertIn("tracker_absent closed", h.journal.getvalue())
        # Once redrawn, the key shows and opens the remaining problem.
        h.wait(5)
        h.loop(1)
        self.assertEqual("TRACKER\nAPI?", h.deck.screen[2][1])
        h.press(2)
        self.assertEqual("doctor_confirm", h.target.page())
        self.assertEqual("tracker_api_changed",
                         h.target.kernel.state("doctor").selected)

    def test_a_probe_redraws_the_group_page(self):
        h = self.start()
        self.probe(h)
        self.group(h, "TRACKER\n1")
        self.assertEqual("NO\nTRACKER", h.deck.screen[2][1])
        h.proc.answer(f"{P.DOCTOR_CMD} --json",
                      json.dumps(P.doctor_report(tracker=True)))
        doctor.probe_thread(h.target.kernel.ctx("doctor"),
                            h.target.kernel.state("doctor").doctor,
                            h.target.kernel.state("doctor").token)
        self.assertEqual("ALL\nOK", h.deck.screen[2][1])

    def test_show_opens_the_group_log(self):
        h = self.start()
        self.probe(h)
        self.group(h, "TRACKER\n1")
        P.tap_job(h, 1)
        (call,) = [c for c in h.steps[-2]["effects"]
                   if c.startswith("gdbus ShowProbeLog")]
        self.assertTrue(call.startswith("gdbus ShowProbeLog tracker "),
                        call)
        payload = json.loads(call.split(" ", 3)[3][1:-1])
        self.assertEqual("broken", payload["state"])
        self.assertIn("sudo -v && echo demo",
                      payload["entries"][0]["detail"])
        self.assertEqual("surveillance_group", h.target.page())

    def test_a_problem_opens_its_confirmation_and_cancel_returns(self):
        h = self.start()
        self.probe(h)
        self.group(h, "TRACKER\n1")
        h.press(P.face_key(h, "NO\nTRACKER"))
        self.assertEqual("doctor_confirm", h.target.page())
        self.assertEqual("tracker_absent",
                         h.target.kernel.state("doctor").selected)
        self.assertEqual("OK\nTRACKER", h.deck.screen[13][1])
        self.assertEqual("OK\nALL EXT", h.deck.screen[14][1])
        h.press(0)  # CANCEL
        self.assertEqual("surveillance_group", h.target.page())
        self.assertEqual("NO\nTRACKER", h.deck.screen[2][1])
        self.assertFalse([c for c in h.proc.calls
                          if "InstallRemoteExtension" in c])

    def test_ok_runs_the_repair_and_returns_to_the_group(self):
        h = self.start()
        h.proc.answer("gdbus-shell InstallRemoteExtension",
                      S.gvariant_string("successful"))
        self.probe(h)
        self.group(h, "TRACKER\n1")
        h.press(P.face_key(h, "NO\nTRACKER"))
        h.proc.answer(f"{P.DOCTOR_CMD} --json",
                      json.dumps(P.doctor_report(tracker=True)))
        P.tap_job(h, P.face_key(h, "OK\nTRACKER"))
        self.assertEqual(
            1, len([c for c in h.steps[-2]["effects"]
                    if c.startswith("gdbus-shell InstallRemoteExtension")]),
        )
        self.assertEqual("surveillance_group", h.target.page())
        h.loop(1)
        self.assertEqual("ALL\nOK", h.deck.screen[2][1])

    def test_a_problem_outside_the_catalogue_opens_the_log(self):
        h = self.start(P.empty_world)
        h.target.kernel.record_failure("timers", "Demo toggle failed")
        self.group(h, "TIMERS\n1")
        P.tap_job(h, P.face_key(h, "PLUGIN\nTIMERS"))
        self.assertEqual("surveillance_group", h.target.page())
        self.assertTrue([c for c in h.steps[-2]["effects"]
                         if c.startswith("gdbus ShowProbeLog")])

    def test_a_group_never_probed_reads_not_probed(self):
        h = self.start(P.empty_world)
        self.group(h, "EXT")
        self.assertEqual("NOT\nPROBED", h.deck.screen[2][1])

    def test_every_label_has_its_french(self):
        fr = i18n.LABELS["fr"]
        for label in ("SHOW", "ALL\nOK", "NOT\nPROBED", "RELOGIN",
                      "SOLVED", "CANCEL", "BACK", "MORE"):
            self.assertIn(label, fr, label)
            for line in fr[label].split("\n"):
                self.assertLessEqual(len(line), 9, label)


class SurveillancePluginTest(unittest.TestCase):
    def test_groups_list_the_catalogue_then_the_others(self):
        snap = {
            "open": {"x": {"group": "plugin.b"}},
            "history": [{"probe_id": "plugin.a"}],
            "probed": {"service": 1.0},
        }
        self.assertEqual(
            list(surveillance.problems.GROUPS) + ["plugin.a", "plugin.b"],
            surveillance.groups(snap),
        )

    def test_age(self):
        self.assertEqual(
            ["now", "1m", "59m", "1h", "2d"],
            [surveillance.age(s) for s in (5, 60, 3599, 3600, 2 * 86400)],
        )

    def test_a_payload_fits_the_extension_limit(self):
        entries = [
            {"time": float(i), "severity": "info", "message": "m",
             "detail": "d" * 4000}
            for i in range(40)
        ]
        text = probe_log.fit({"title": "t", "entries": entries})
        self.assertLessEqual(len(text.encode()), probe_log.PAYLOAD_MAX)
        kept = json.loads(text)["entries"]
        self.assertEqual(39.0, kept[0]["time"])  # the newest stay

    def test_a_log_window_that_does_not_open_is_no_alert(self):
        with S.Harness(S.PackageTarget(), 5, 3) as h:
            P.empty_world(h)
            h.proc.answer("gdbus ShowProbeLog", returncode=1)
            h.boot()
            h.goto("surveillance")
            h.press(1)  # the group page
            h.press(1)  # SHOW
            h.run_threads()
            h.loop(1)
            self.assertEqual("ERR", h.deck.screen[1][1])
            self.assertEqual({}, h.target.kernel.alerts.open)

    def test_the_history_ages_move_on_without_a_new_alert(self):
        with S.Harness(S.PackageTarget(), 5, 3) as h:
            P.empty_world(h)
            h.boot()
            h.target.kernel.ctx("p").report("demo_a", "broken", "m")
            h.goto("surveillance_history")
            self.assertTrue(h.deck.screen[1][1].startswith("now"))
            h.wait(surveillance.AGE_REFRESH_SEC)
            h.loop(1)
            self.assertTrue(h.deck.screen[1][1].startswith("1m"))

    def test_the_home_key_takes_the_last_key_without_a_button(self):
        with S.Harness(S.PackageTarget(), 3, 2) as h:
            P.empty_world(h)
            h.boot()
            self.assertEqual("SURV", h.deck.screen[5][1])
            h.press(5)
            self.assertEqual("surveillance", h.target.page())


class TranslatorDepsTest(unittest.TestCase):
    def test_no_stt_backend_reports_translator_deps(self):
        with S.Harness(S.PackageTarget(), 5, 3) as h:
            P.empty_world(h)
            S.TRANSLATOR.stt = []
            h.boot()
            h.goto("translator")
            h.press(h.target.kernel.page_keys["translator"]["record"])
            book = h.target.kernel.alerts.snapshot()
            self.assertEqual(["translator_deps"], sorted(book["open"]))
            self.assertEqual(
                "translator", book["open"]["translator_deps"]["group"]
            )
            self.assertIn("no STT backend", h.journal.getvalue())

    def test_a_recording_that_starts_resolves_translator_deps(self):
        with S.Harness(S.PackageTarget(), 5, 3) as h:
            P.empty_world(h)
            stt = S.TRANSLATOR.stt
            S.TRANSLATOR.stt = []
            h.boot()
            h.goto("translator")
            record = h.target.kernel.page_keys["translator"]["record"]
            h.press(record)
            self.assertIn("translator_deps",
                          h.target.kernel.alerts.snapshot()["open"])
            # The backend installed since: the next press finds it.
            S.TRANSLATOR.stt = stt
            h.wait(1)
            h.press(record)
            self.assertNotIn("translator_deps",
                             h.target.kernel.alerts.snapshot()["open"])


class TodoTerminalTest(unittest.TestCase):
    def test_ptyxis_comes_first(self):
        with S.Harness(S.PackageTarget(), 5, 3) as h:
            P.launch_world(h)
            h.which.add("ptyxis")
            h.boot()
            P.tap_job(h, P.face_key(h, "TODO"))
            popens = [c for s in h.steps for c in s["effects"]
                      if c.startswith("popen")]
            self.assertEqual("ptyxis", json.loads(popens[0][6:])[0])


if __name__ == "__main__":
    unittest.main()
