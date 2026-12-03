#!/usr/bin/env python3
# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The Resources plugin and the gauges of ui/gauge.py.

The pages themselves are pinned by the resources__* goldens of
test_erplibre_streamdeck_pages; this file checks what a golden does not
show: the gauge geometry at any key size, the paging arithmetic, how
the shared module is loaded and refused, the slow thread's passes, and
the real system_resources of the ERPLibre checkout, when there is one,
against the names the plugin calls."""

import json
import os
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import streamdeck_stubs as S  # noqa: E402

S.install()
from erplibre_streamdeck import paths  # noqa: E402
from erplibre_streamdeck.plugins import resources as R  # noqa: E402
from erplibre_streamdeck.ui import colors, gauge, i18n, icons  # noqa: E402
from erplibre_streamdeck.ui import render  # noqa: E402


def _fake_module():
    """A fresh copy of the test double of system_resources."""
    module, error = R.load_module(_fake_checkout())
    assert error is None, error
    return module


def _fake_checkout():
    S.wipe()
    S.install_fake_resources()
    return S.FAKE_REPO


def _ops(style, w, h, part=0.5, value="42%", label="CPU"):
    draw = S.FakeDraw()
    gauge.draw_gauge(draw, w, h, style, part, (1, 2, 3), value, label)
    return draw.ops


class GaugeTest(unittest.TestCase):
    def setUp(self):
        render.STYLE.font_scale = render.FONT_SCALE_DEFAULT

    def test_an_unknown_style_is_the_default(self):
        for value in (None, "", "BAR", 3, "pie"):
            self.assertEqual("bar", gauge.style_or_default(value))
        for style in gauge.STYLES:
            self.assertEqual(style, gauge.style_or_default(style))

    def test_every_level_has_its_colour(self):
        self.assertEqual(colors.GAUGE_OK, gauge.level_color("ok"))
        self.assertEqual(colors.GAUGE_WARN, gauge.level_color("warn"))
        self.assertEqual(colors.GAUGE_CRIT, gauge.level_color("crit"))
        self.assertEqual(colors.GAUGE_NA, gauge.level_color("na"))
        self.assertEqual(colors.GAUGE_NA, gauge.level_color("other"))

    def test_the_bar_fills_from_the_bottom(self):
        rects = [op for op in _ops("bar", 100, 100) if op[0] == "rectangle"]
        track, fill = rects
        self.assertEqual([8.0, 6.0, 92.0, 94.0], track[1])
        self.assertEqual([8.0, 50.0, 92.0, 94.0], fill[1])
        self.assertEqual({"fill": [1, 2, 3]}, fill[2])

    def test_the_ring_sweeps_from_its_lower_left_end(self):
        arcs = [op for op in _ops("ring", 100, 100) if op[0] == "arc"]
        self.assertEqual([135, 405], arcs[0][2:4])
        self.assertEqual([135, 270.0], arcs[1][2:4])

    def test_the_line_fills_from_the_left(self):
        rects = [op for op in _ops("line", 100, 100) if op[0] == "rectangle"]
        self.assertEqual([10.0, 86.0, 90.0, 94.0], rects[0][1])
        self.assertEqual([10.0, 86.0, 50.0, 94.0], rects[1][1])

    def test_shapes_scale_with_the_key(self):
        for style in gauge.STYLES:
            small = [
                op for op in _ops(style, 72, 72)
                if op[0] in ("rectangle", "arc")
            ]
            big = [
                op for op in _ops(style, 144, 144)
                if op[0] in ("rectangle", "arc")
            ]
            for a, b in zip(small, big, strict=True):
                self.assertEqual(
                    [round(2 * v, 1) for v in a[1]],
                    [round(v, 1) for v in b[1]],
                    style,
                )

    def test_no_value_draws_the_track_alone(self):
        for style, shape in (("bar", "rectangle"), ("ring", "arc"),
                             ("line", "rectangle")):
            for part in (None, 0):
                shapes = [
                    op for op in _ops(style, 72, 72, part)
                    if op[0] == shape
                ]
                self.assertEqual(1, len(shapes), (style, part))

    def test_a_part_outside_the_range_is_bounded(self):
        rects = [
            op for op in _ops("bar", 100, 100, part=3.5)
            if op[0] == "rectangle"
        ]
        self.assertEqual(rects[0][1], rects[1][1])

    def test_a_long_value_shrinks_to_the_key_width(self):
        texts = [
            op for op in _ops("bar", 72, 72, value="1023.9M/s")
            if op[0] == "text"
        ]
        size = texts[1][3]["font"]
        self.assertLess(size, round(72 * gauge.VALUE_SIZE))
        self.assertLessEqual(9 * size * 0.6, 72 * gauge.TEXT_WIDTH)

    def test_the_text_follows_the_font_scale(self):
        def value_size():
            texts = [op for op in _ops("bar", 100, 100) if op[0] == "text"]
            return texts[1][3]["font"]

        base = value_size()
        render.STYLE.font_scale = 1.5
        try:
            self.assertGreater(value_size(), base)
        finally:
            render.STYLE.font_scale = render.FONT_SCALE_DEFAULT

    def test_the_ring_writes_its_label_on_one_line(self):
        texts = [
            op[2] for op in _ops("ring", 72, 72, label="DISK\n/home")
            if op[0] == "text"
        ]
        self.assertIn("DISK /home", texts)

    def test_the_edge_draws_a_thin_bar(self):
        draw = S.FakeDraw()
        gauge.edge(draw, 72, 72, 0.5, (9, 9, 9))
        self.assertEqual(2, len(draw.ops))
        self.assertEqual(36.0, draw.ops[1][1][2])

    def test_the_icons_exist(self):
        for name in ("resources", "gear"):
            draw = S.FakeDraw()
            icons.ICONS[name](draw, 72, 72)
            self.assertTrue(draw.ops, name)


class HomeFaceTest(unittest.TestCase):
    """The RSRC button draws the CPU share in the GEAR page's style."""

    def setUp(self):
        render.STYLE.font_scale = render.FONT_SCALE_DEFAULT

    def ctx(self, style, cpu):
        ns = types.SimpleNamespace(style=style, cpu=cpu)
        return types.SimpleNamespace(state=lambda: ns, t=i18n.t)

    def test_before_the_first_read_the_icon_shows(self):
        face = R._home_face(self.ctx("ring", None))
        self.assertEqual(("resources", "RSRC"), (face.icon, face.text))
        self.assertIsNone(face.extra_draw)

    def test_the_cpu_gauge_follows_the_chosen_style(self):
        cpu = {"part": 0.5, "level": "warn", "text": "50%"}
        for style in gauge.STYLES:
            face = R._home_face(self.ctx(style, cpu))
            self.assertEqual(colors.RES_TITLE, face.color)
            self.assertIsNone(face.icon)
            self.assertEqual("", face.text)
            draw, want = S.FakeDraw(), S.FakeDraw()
            face.extra_draw(draw, 72, 72)
            gauge.draw_gauge(
                want, 72, 72, style, 0.5, gauge.level_color("warn"),
                "50%", "RSRC",
            )
            self.assertEqual(want.ops, draw.ops, style)
        # The three styles draw three different pictures.
        pictures = set()
        for style in gauge.STYLES:
            draw = S.FakeDraw()
            R._home_face(self.ctx(style, cpu)).extra_draw(draw, 72, 72)
            pictures.add(repr(draw.ops))
        self.assertEqual(len(gauge.STYLES), len(pictures))


class PagingTest(unittest.TestCase):
    SLOTS = [1, 2, 3, 4]

    def test_metrics_that_fit_take_every_slot(self):
        self.assertEqual(
            (self.SLOTS, None, 0, 0, 1), R.paging(4, self.SLOTS, 0)
        )
        self.assertEqual(
            (self.SLOTS, None, 0, 0, 1), R.paging(2, self.SLOTS, 3)
        )

    def test_more_takes_the_last_slot(self):
        self.assertEqual(([1, 2, 3], 4, 0, 0, 2), R.paging(5, self.SLOTS, 0))
        self.assertEqual(([1, 2, 3], 4, 3, 1, 2), R.paging(5, self.SLOTS, 3))

    def test_an_offset_past_the_end_starts_again(self):
        self.assertEqual(0, R.paging(5, self.SLOTS, 6)[2])
        self.assertEqual(0, R.paging(5, self.SLOTS, -1)[2])

    def test_an_offset_inside_a_page_snaps_to_its_start(self):
        self.assertEqual(3, R.paging(7, self.SLOTS, 4)[2])


class LoadModuleTest(unittest.TestCase):
    def setUp(self):
        S.install()
        S.wipe()

    def test_without_a_checkout(self):
        self.assertEqual((None, "no ERPLibre checkout"), R.load_module(None))

    def test_a_missing_file(self):
        module, error = R.load_module(S.FAKE_REPO)
        self.assertIsNone(module)
        self.assertTrue(error.endswith("system_resources.py missing"))

    def test_a_module_that_raises(self):
        target = S.FAKE_REPO / "script" / "todo" / "system_resources.py"
        target.write_text("raise RuntimeError('boom')\n", encoding="utf-8")
        module, error = R.load_module(S.FAKE_REPO)
        self.assertIsNone(module)
        self.assertIn("RuntimeError('boom')", error)
        self.assertNotIn(R.MODULE_NAME, sys.modules)

    def test_a_module_without_a_required_name(self):
        target = S.FAKE_REPO / "script" / "todo" / "system_resources.py"
        target.write_text("def Sampler():\n    pass\n", encoding="utf-8")
        module, error = R.load_module(S.FAKE_REPO)
        self.assertIsNone(module)
        self.assertIn("lacks fraction, level", error)

    def test_the_double_loads(self):
        module = _fake_module()
        self.assertTrue(all(hasattr(module, n) for n in R.REQUIRED))


class MetricsTest(unittest.TestCase):
    def setUp(self):
        self.module = _fake_module()

    def test_decorate_adds_the_part_and_the_level(self):
        m = self.module.metric("ram", "ram", "RAM", 70, 0, 100)
        self.assertEqual(
            (0.7, "warn"), (R.decorate(self.module, m)["part"],
                            R.decorate(self.module, m)["level"])
        )

    def test_an_unavailable_metric_is_na(self):
        m = self.module.metric("io", "io", "IO", None)
        d = R.decorate(self.module, m)
        self.assertEqual((None, "na"), (d["part"], d["level"]))
        gone = R.unavailable(R.decorate(
            self.module, self.module.metric("cpu", "cpu", "CPU", 50)
        ))
        self.assertEqual(
            (None, "N/A", False, None, "na"),
            (gone["value"], gone["text"], gone["available"], gone["part"],
             gone["level"]),
        )

    def test_merge_orders_the_slow_metrics(self):
        fast = self.module.Sampler().sample()
        web = self.module.internet_metric()
        merged = R.merge(self.module, fast, {"internet": [web]})
        kinds = [m["kind"] for m in merged]
        self.assertEqual(
            kinds.index("internet"), kinds.index("fd") - 1
        )
        self.assertEqual(kinds.index("fd"), kinds.index("swap") - 1)

    def test_a_metric_s_own_thresholds_set_its_level(self):
        fd = [m for m in self.module.METRICS if m["kind"] == "fd"][0]
        self.assertEqual("crit", R.decorate(self.module, fd)["level"])
        plain = self.module.metric("ram", "ram", "RAM", 82)
        self.assertEqual("warn", R.decorate(self.module, plain)["level"])

    def test_merge_without_a_sample_gives_the_placeholders(self):
        self.assertEqual(
            list(R.PLACEHOLDERS), R.merge(self.module, None, {})
        )
        self.assertEqual(list(R.PLACEHOLDERS), R.merge(None, [], {}))


class FakeContext:
    """What slow_pass and slow_loop use of a Context."""

    def __init__(self, page=R.PAGE):
        self.page = page
        self.lock = threading.Lock()
        self.ns = types.SimpleNamespace(slow={})

    def locked(self):
        return self.lock

    def state(self):
        return self.ns


class SlowThreadTest(unittest.TestCase):
    def setUp(self):
        self.module = _fake_module()
        self.ctx = FakeContext()
        self.stop = threading.Event()

    def nvidia(self, answers):
        self.module.nvidia_metrics = mock.Mock(side_effect=answers)

    def test_each_source_is_read_and_kept_decorated(self):
        gpu = self.module.metric("gpu", "gpu", "GPU", 90)
        self.nvidia([[gpu]])
        want, last = {"nvidia", "internet"}, {}
        R.slow_pass(self.ctx, self.module, want, last, 100.0, self.stop)
        slow = self.ctx.ns.slow
        self.assertEqual("crit", slow["nvidia"][0]["level"])
        self.assertEqual("OK", slow["internet"][0]["text"])
        self.assertEqual({"nvidia": 100.0, "internet": 100.0}, last)

    def test_a_source_waits_for_its_period(self):
        self.nvidia([[], [], []])
        want, last = {"nvidia", "internet"}, {}
        R.slow_pass(self.ctx, self.module, want, last, 100.0, self.stop)
        self.module.INTERNET["state"] = "none"
        try:
            R.slow_pass(self.ctx, self.module, want, last,
                        100.0 + R.NVIDIA_SEC, self.stop)
            self.assertEqual("OK", self.ctx.ns.slow["internet"][0]["text"])
            self.assertEqual(2, self.module.nvidia_metrics.call_count)
            R.slow_pass(self.ctx, self.module, want, last,
                        100.0 + R.INTERNET_SEC, self.stop)
            self.assertEqual(
                "OFFLINE", self.ctx.ns.slow["internet"][0]["text"]
            )
        finally:
            self.module.INTERNET["state"] = "full"

    def test_a_failing_nvidia_smi_keeps_its_metrics_as_na(self):
        gpu = self.module.metric("gpu", "gpu", "GPU", 40)
        self.nvidia([[gpu], []])
        want, last = {"nvidia"}, {}
        R.slow_pass(self.ctx, self.module, want, last, 0.0, self.stop)
        R.slow_pass(self.ctx, self.module, want, last, 10.0, self.stop)
        kept = self.ctx.ns.slow["nvidia"]
        self.assertEqual(["gpu"], [m["id"] for m in kept])
        self.assertEqual(("N/A", "na"), (kept[0]["text"], kept[0]["level"]))

    def test_a_tool_gone_leaves_want_and_its_metrics(self):
        self.ctx.ns.slow["internet"] = [{"id": "internet"}]
        self.module.INTERNET["state"] = None
        try:
            want = {"internet"}
            R.slow_pass(self.ctx, self.module, want, {}, 0.0, self.stop)
        finally:
            self.module.INTERNET["state"] = "full"
        self.assertEqual(set(), want)
        self.assertEqual({}, self.ctx.ns.slow)

    def test_nothing_is_kept_once_stopped(self):
        self.stop.set()
        R.slow_pass(self.ctx, self.module, {"internet"}, {}, 0.0, self.stop)
        self.assertEqual({}, self.ctx.ns.slow)

    def test_the_loop_ends_on_stop_and_reads_only_while_shown(self):
        self.ctx.page = "idle"
        calls = []

        def wait(seconds):
            calls.append(seconds)
            self.stop.set()

        self.stop.wait = wait
        R.slow_loop(self.ctx, self.module, {"internet"}, self.stop)
        self.assertEqual([R.SLOW_TICK_SEC], calls)
        self.assertEqual({}, self.ctx.ns.slow)

    def test_the_loop_ends_when_no_source_is_left(self):
        self.module.INTERNET["state"] = None
        try:
            R.slow_loop(self.ctx, self.module, {"internet"}, self.stop)
        finally:
            self.module.INTERNET["state"] = "full"
        self.assertFalse(self.stop.is_set())


class PluginInKernelTest(unittest.TestCase):
    """The plugin booted by the kernel on a FakeDeck (Harness)."""

    def boot(self, h, *which):
        S.install_fake_resources()
        h.which.update(which)
        h.boot()
        return h.target.kernel

    def test_no_thread_without_nvidia_nor_nmcli(self):
        with S.Harness(S.PackageTarget(), 5, 3) as h:
            self.boot(h)
            targets = [job.target for job in S.FakeThread.queue]
            self.assertNotIn(R.slow_loop, targets)

    def test_nmcli_starts_the_thread_whose_pass_adds_web(self):
        with S.Harness(S.PackageTarget(), 8, 4) as h:
            kernel = self.boot(h, "nmcli")
            jobs = [j for j in S.FakeThread.queue if j.target is R.slow_loop]
            self.assertEqual(1, len(jobs))
            self.assertTrue(jobs[0].daemon)
            ctx, module, want, stop = jobs[0].args
            self.assertEqual({"internet"}, want)
            h.goto("resources")
            R.slow_pass(ctx, module, want, {}, 0.0, stop)
            h.loop(1)
            labels = [
                op[2] for face in h.deck.rendering() if face and len(face) > 3
                for op in face[3] if op[0] == "text"
            ]
            self.assertIn("WEB", labels)
            kernel.shutdown()
            self.assertTrue(stop.is_set())

    def test_the_gauge_setting_is_read_at_setup(self):
        with S.Harness(S.PackageTarget(), 5, 3) as h:
            h.write_json(
                "CONFIG/erplibre-home/settings.json",
                {"resources_gauge": "ring", "font_scale": 1.0},
            )
            kernel = self.boot(h)
            self.assertEqual("ring", kernel.state("resources").style)

    def test_an_unknown_gauge_setting_gives_the_default(self):
        with S.Harness(S.PackageTarget(), 5, 3) as h:
            h.write_json(
                "CONFIG/erplibre-home/settings.json",
                {"resources_gauge": "pie", "show_labels": True},
            )
            kernel = self.boot(h)
            self.assertEqual("bar", kernel.state("resources").style)
            h.goto("resources_gauge")
            h.press(3)  # LINE
            settings = json.loads(
                (S.CONFIG / "erplibre-home" / "settings.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(
                {"resources_gauge": "line", "show_labels": True}, settings
            )

    def test_without_the_module_the_reason_is_written_once(self):
        with S.Harness(S.PackageTarget(), 5, 3) as h:
            h.boot()
            h.goto("resources")
            h.loop(10)  # two page polls, 2 s apart
            lines = [
                line for line in h.journal.getvalue().splitlines()
                if "resources: system_resources unavailable" in line
            ]
            # One from setup, one from the first poll; the second
            # poll repeats it silently.
            self.assertEqual(2, len(lines))

    def test_a_missing_module_is_expected_by_the_hot_reload(self):
        """Its return reloads the deck: setup() gives its path, missing,
        to hot_reload.expect()."""
        expected = R.hot_reload._EXPECTED
        with mock.patch.dict(expected, clear=True):
            with S.Harness(S.PackageTarget(), 5, 3) as h:
                h.boot()
                path = Path(paths.REPO_ROOT).joinpath(*R.MODULE_REL)
                self.assertEqual({os.path.abspath(path): None}, expected)

    def test_a_loaded_module_is_not_expected(self):
        expected = R.hot_reload._EXPECTED
        with mock.patch.dict(expected, clear=True):
            with S.Harness(S.PackageTarget(), 5, 3) as h:
                self.boot(h)
                self.assertEqual({}, expected)


class FdPressTest(unittest.TestCase):
    """A press on the FD gauge opens TODO on that process's limit."""

    def setUp(self):
        self.h = S.Harness(S.PackageTarget(), 8, 4).__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        S.install_fake_resources()
        self.launcher = S.FAKE_REPO.joinpath(*R.FD_LIMIT_REL)
        self.launcher.write_text("", encoding="utf-8")
        self.popens = []
        self.h.patch(
            R.doctor_client.subprocess, "Popen",
            lambda argv, **kw: self.popens.append((argv, kw)),
        )
        self.kernel = self.h.boot().target.kernel
        self.h.goto("resources")
        self.h.loop(1)

    def fd_key(self):
        """The key whose gauge reads FD, and its metric."""
        st = self.kernel.state("resources")
        keys, _, first, _, _ = R.paging(
            len(st.metrics), list(range(1, 31)), st.offset
        )
        for key, m in zip(keys, st.metrics[first:]):
            if m["kind"] == "fd":
                return key, m
        self.fail("no FD gauge")

    def labels(self, key):
        face = self.h.deck.rendering()[key]
        return [op[2] for op in face[3] if op[0] == "text"]

    def test_the_fd_gauge_renders_red_with_its_process(self):
        key, m = self.fd_key()
        self.assertEqual(("crit", 0.82), (m["level"], m["part"]))
        self.assertIn("FD\nworker", self.labels(key))
        self.assertIn("82%", self.labels(key))

    def test_its_press_opens_todo_on_the_pid_from_the_checkout(self):
        key, _ = self.fd_key()
        self.h.press(key)
        self.assertEqual([], self.popens)  # a job: not under the lock
        self.h.run_threads()
        self.h.loop(1)
        root = str(paths.REPO_ROOT)
        self.assertEqual(
            [(
                ["gnome-terminal", "--working-directory", root, "--",
                 "./script/todo/source_todo.sh", "fd-limit", "4242"],
                root,
            )],
            [(argv, kw["cwd"]) for argv, kw in self.popens],
        )

    def test_without_a_pid_nothing_starts(self):
        key, m = self.fd_key()
        del m["pid"]
        self.h.press(key)
        self.h.run_threads()
        self.assertEqual([], self.popens)
        self.assertEqual({}, self.kernel.busy)

    def test_another_gauge_takes_no_press(self):
        self.h.press(1)  # CPU
        self.h.run_threads()
        self.assertEqual([], self.popens)

    def test_without_the_launcher_it_flashes_err(self):
        self.launcher.unlink()
        key, _ = self.fd_key()
        self.h.press(key)
        self.h.run_threads()
        self.assertEqual([], self.popens)
        self.assertIn("source_todo.sh missing", self.h.journal.getvalue())

    def test_the_argv_needs_a_checkout_and_an_int_pid(self):
        self.assertEqual(
            ["./script/todo/source_todo.sh", "fd-limit", "7"],
            R.fd_limit_argv("/x", 7),
        )
        for root, pid in (
            (None, 7), ("/x", None), ("/x", "7"), ("/x", True),
            ("/x", 0), ("/x", -3),
        ):
            self.assertIsNone(R.fd_limit_argv(root, pid), (root, pid))


class FrenchLabelsTest(unittest.TestCase):
    def test_every_resources_label_has_its_french(self):
        fr = i18n.LABELS["fr"]
        for label in ("RSRC", "DISK", "NET", "FD", "N/A", "MORE",
                      "GAUGE"):
            self.assertIn(label, fr)
        for label in gauge.STYLE_LABELS.values():
            self.assertIn(label, fr)


@unittest.skipUnless(
    paths.REPO_ROOT is not None
    and Path(paths.REPO_ROOT).joinpath(*R.MODULE_REL).is_file(),
    "no ERPLibre checkout with system_resources",
)
class RealModuleTest(unittest.TestCase):
    """The checkout's own system_resources: the names the plugin calls,
    and one real sample of this host in the shape the plugin reads."""

    def test_the_checkout_module_serves_the_plugin(self):
        module, error = R.load_module(paths.REPO_ROOT)
        self.assertIsNone(error)
        sampler = module.Sampler(repo_root=str(paths.REPO_ROOT))
        sample = sampler.sample()
        self.assertEqual("cpu", sample[0]["kind"])
        for m in sample:
            d = R.decorate(module, m)
            self.assertIn(d["level"], ("ok", "warn", "crit", "na"))
            for key in ("id", "label", "text", "available", "device"):
                self.assertIn(key, d)
        self.assertEqual(
            list(module.ORDER[:4]), ["cpu", "ram", "disk", "net"]
        )
        self.assertEqual(
            {"cpu", "ram", "disk", "net"},
            {m["kind"] for m in R.PLACEHOLDERS},
        )


if __name__ == "__main__":
    unittest.main()
