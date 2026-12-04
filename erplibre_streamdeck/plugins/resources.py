# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Resources page: the workstation's gauges, and the RSRC home button.

The metrics come from ERPLibre's script/todo/system_resources.py, which
setup() loads from paths.REPO_ROOT (load_module). Its Sampler reads
/proc and /sys only, so a Poll samples it every POLL_SEC while the page
shows. The two reads that run a command, nvidia-smi and nmcli, run in a
thread of this plugin, started by setup() when the host has either: it
reads them while the page shows and keeps their last answer in
state().slow, under the kernel lock; the poll's store merges them.
Without the module (no ERPLibre checkout, or one that lacks a name of
REQUIRED) the page shows the gauges of PLACEHOLDERS as N/A and the poll
writes the reason once while it lasts (RepeatLog); the module's path is
then given to hot_reload.expect(), so that its return or its fix
reloads the deck, which loads it again.

Page "resources": key 0 BACK, the last key GEAR, the keys between them
one metric each, in system_resources.ORDER. When the metrics outnumber
those keys, the one before GEAR is MORE: it shows the next keyful, and
after the last one the first again. A metric the host does not have is
absent from the sample, so it takes no key; one the host has but could
not read this time is a grey N/A gauge.

Page "resources_gauge" (GEAR): BACK, then one key per style of
ui/gauge.py, the chosen one highlighted. The choice is the
`resources_gauge` key of settings.json, read at setup.

A gauge whose press opens something (press_action) carries
gauge.press_mark in its upper right corner; the others only show.

A press on the FD gauge (kind "fd": the current user's process
nearest its open-files limit, with its "pid") opens TODO on that
process's limit, `todo.py fd-limit <pid>` (fd_limit_argv) in a
terminal of doctor_client, from the checkout, as a job; prlimit's sudo
is asked in that terminal. It does so only while the gauge is red
(level "crit", the module's FD_CRIT): under that alert the limit has
room and the gauge takes no press.

A press on a gauge whose kind is in the module's DETAIL_KINDS opens
page "resources_detail" on that kind: BACK, with the kind's title
under it, the rows of module.Details.read() between, drawn as the
gauges are (every temperature, every swap and zram, the processes by
CPU or memory, the processes using the GPU, every disk), MORE when
they outnumber the keys, and on the last key SORT when Details.sorts()
offers orders: it switches to the next one and reads it as a job, the
rows of the previous order showing meanwhile. A row takes no press. One
Details per module load keeps the CPU times between reads; a poll
reads it every DETAIL_SEC while the page shows, /proc and /sys only.
A kind for which Details.needs_command() is true (nvidia-smi) is read
as a job instead, at the open then every DETAIL_JOB_SEC by the page's
tick, since a command must not run in the loop thread.

The power profile is a source of the slow thread when the module has
power_profile_metric and the host powerprofilesctl. A press on its
gauge opens page "resources_power": BACK, then one key per profile,
the active one highlighted. A press on another runs
module.set_power_profile() as a job, reads the profile again in that
job, and returns to the Resources page with OK, or stays with ERR and
the reason. The other gauges take no press.

Every name above beyond REQUIRED is read with getattr: an ERPLibre
checkout that lacks one shows no detail page or no power key, and its
gauges take no press.

The home button shows the CPU share as a gauge in the same chosen
style, read by a second poll while the home screen shows that button;
before the first read it shows its icon."""

import importlib.util
import os
import shutil
import sys
import threading
import time
from pathlib import Path

from erplibre_streamdeck import doctor_client, hot_reload, paths
from erplibre_streamdeck.plugin import (
    PLUGIN_API, HomeButton, KeyFace, Page, Plugin, Poll, RepeatLog,
)
from erplibre_streamdeck.ui import colors, gauge, pager, render

PAGE = "resources"
GAUGE_PAGE = "resources_gauge"
DETAIL_PAGE = "resources_detail"
POWER_PAGE = "resources_power"
SETTING = "resources_gauge"
POLL_SEC = 2.0
HOME_POLL_SEC = 2.0
# The slow thread wakes this often, and reads each source when its own
# period has elapsed and the page shows.
SLOW_TICK_SEC = 2.0
NVIDIA_SEC = 4.0
INTERNET_SEC = 30.0
POWER_SEC = 10.0
# The detail page's poll, and the jobs of a detail that runs a command.
DETAIL_SEC = 2.0
DETAIL_JOB_SEC = 4.0
# The title under BACK on the detail page of each kind.
DETAIL_TITLES = {
    "cpu": "CPU", "ram": "RAM", "cpu_temp": "TEMP", "gpu_temp": "TEMP",
    "swap": "SWAP", "gpu": "GPU", "gpu_mem": "GPU", "disk": "DISK",
}
# The SORT key's word for each order of Details.sorts().
SORT_LABELS = {"cpu": "CPU", "mem": "MEM"}
# The profiles when the module names none, and their short labels.
POWER_PROFILES = ("power-saver", "balanced", "performance")
POWER_SHORT = {"power-saver": "ECO", "balanced": "BAL", "performance": "PERF"}
# Where system_resources lives in the ERPLibre checkout, and the names
# this plugin calls in it.
MODULE_REL = ("script", "todo", "system_resources.py")
MODULE_NAME = "erplibre_streamdeck_system_resources"
REQUIRED = (
    "Sampler", "fraction", "level", "metric", "sort_metrics",
    "read_cpu_times", "cpu_percent", "has_nvidia", "nvidia_metrics",
    "internet_metric",
)
# What the page shows without the module: the gauges every host has.
PLACEHOLDERS = tuple(
    {
        "id": kind, "kind": kind, "label": label, "value": None,
        "text": "N/A", "available": False, "device": "",
        "part": None, "level": "na",
    }
    for kind, label in (
        ("cpu", "CPU"), ("ram", "RAM"), ("disk", "DISK"), ("net", "NET"),
    )
)
# What a press on the FD gauge runs, from the checkout, with the pid:
# todo.py through the tooling venv that conf/python-erplibre-venv names,
# or, while that venv does not exist yet, source_todo.sh, which builds
# it first (pip and npm on every run).
FD_LIMIT_REL = ("script", "todo", "source_todo.sh")
FD_TODO_REL = ("script", "todo", "todo.py")
FD_VENV_CONF = ("conf", "python-erplibre-venv")
FD_LIMIT_COMMAND = "fd-limit"
# The preview share of the style keys of the gauge page.
PREVIEW_PART = 0.62
# The longest device name a gauge label shows.
DEVICE_CHARS = 7


def _log(msg):
    """Context.log's line, for the reads that take no Context."""
    print(f"[erplibre-home] resources: {msg}", file=sys.stderr, flush=True)


class _Runtime:
    """What the polls' reads use without a Context: the module, the
    Sampler, the reason the module did not load, and the CPU times of
    the home poll's last pass. setup() fills it from Kernel.__init__,
    before the loop thread exists, without the kernel lock; only the
    loop thread reads it afterwards."""

    def __init__(self):
        self.reset()

    def reset(self):
        """The state before setup(); each poll's journal starts afresh."""
        self.module = None
        self.sampler = None
        self.details = None
        # (kind, sort) the detail poll reads; set under the lock by the
        # detail page, read by the poll without it (one assignment).
        self.detail_want = None
        self.error = "not set up"
        self.cpu_prev = None
        self.page_log = RepeatLog(_log, "Resources")
        self.home_log = RepeatLog(_log, "Resources CPU")
        self.detail_log = RepeatLog(_log, "Resources detail")


_RT = _Runtime()
# Held by each Details.read() (read_detail).
_DETAILS_LOCK = threading.Lock()


def load_module(root):
    """(system_resources, None) from the checkout `root`, or (None,
    reason). The module is executed afresh under MODULE_NAME, with
    `root` appended to sys.path for its own `script.todo` imports; a
    module that lacks a name of REQUIRED is refused."""
    if root is None:
        return None, "no ERPLibre checkout"
    path = Path(root).joinpath(*MODULE_REL)
    if not path.is_file():
        return None, f"{path} missing"
    if str(root) not in sys.path:
        sys.path.append(str(root))
    spec = importlib.util.spec_from_file_location(MODULE_NAME, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[MODULE_NAME] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        sys.modules.pop(MODULE_NAME, None)
        return None, f"{path}: {exc!r}"
    missing = [name for name in REQUIRED if not hasattr(module, name)]
    if missing:
        return None, f"{path} lacks {', '.join(missing)}"
    return module, None


def decorate(module, m):
    """A copy of metric `m` with "part" (module.fraction) and "level"
    (module.level), the two values a render needs; an unavailable
    metric is "na" with no part."""
    if not m.get("available"):
        return dict(m, part=None, level="na")
    return dict(m, part=module.fraction(m), level=module.level(m))


def unavailable(m):
    """A copy of a decorated metric `m` read no more: N/A, grey."""
    return dict(
        m, value=None, text="N/A", available=False, part=None, level="na"
    )


def merge(module, fast, slow):
    """The page's metrics: the Sampler's `fast` list and the slow
    thread's lists of `slow` (source -> list) in ORDER; PLACEHOLDERS
    when `fast` is None (the module is missing or the sample failed)."""
    if fast is None or module is None:
        return list(PLACEHOLDERS)
    extra = [m for source in sorted(slow) for m in slow[source]]
    return list(module.sort_metrics(list(fast) + extra))


def paging(count, slots, offset):
    """How `count` metrics fill the keys `slots` from metric `offset`:
    (metric keys, MORE key or None, first metric shown, page index,
    page count). MORE takes the last slot only when the metrics do
    not fit; an offset past the end starts again at 0."""
    if count <= len(slots):
        return list(slots), None, 0, 0, 1
    keys, more = list(slots[:-1]), slots[-1]
    per = len(keys)
    pages = -(-count // per)
    first = offset if 0 <= offset < count else 0
    first -= first % per
    return keys, more, first, first // per, pages


# ------------------------------------------------------------ slow thread


# The last error each slow source raised: written once while it repeats.
_SLOW_ERRORS = {}


def _slow_read(module, source):
    """The answer of one slow source: a list of metrics, [] when the
    read fails, None when its tool has gone. A read that raises counts
    as failed ([]), so the thread lives on; its error is written once
    while it repeats."""
    try:
        if source == "nvidia":
            answer = module.nvidia_metrics()
        else:
            read = (
                module.internet_metric if source == "internet"
                else module.power_profile_metric
            )
            one = read()
            answer = None if one is None else [one]
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
        if _SLOW_ERRORS.get(source) != error:
            _SLOW_ERRORS[source] = error
            _log(f"slow source {source} failed: {error}")
        return []
    _SLOW_ERRORS.pop(source, None)
    return answer


def slow_pass(ctx, module, want, last, now, stop):
    """One pass of the slow thread, without the lock: read each source
    of `want` ("nvidia", "internet", "power") whose period has elapsed
    since `last[source]`, then keep the answers in state().slow under
    the lock, unless `stop` is set. A source whose tool has gone (None)
    leaves `want` and its metrics; a failing read ([], or one that
    raises) keeps its metrics as N/A."""
    found = {}
    periods = {
        "nvidia": NVIDIA_SEC, "internet": INTERNET_SEC, "power": POWER_SEC,
    }
    for source in sorted(want):
        if now - last.get(source, float("-inf")) < periods[source]:
            continue
        last[source] = now
        answer = _slow_read(module, source)
        if answer is None:
            want.discard(source)
        found[source] = answer
    if not found:
        return
    with ctx.locked():
        if stop.is_set():
            return
        slow = ctx.state().slow
        for source, answer in found.items():
            if answer is None:
                slow.pop(source, None)
            elif not answer:
                slow[source] = [unavailable(m) for m in slow.get(source, [])]
            else:
                slow[source] = [decorate(module, m) for m in answer]


def slow_loop(ctx, module, want, stop):
    """The slow thread: every SLOW_TICK_SEC, a slow_pass while the
    Resources page shows, until `stop` is set or `want` is empty."""
    last = {}
    while want and not stop.is_set():
        with ctx.locked():
            shown = ctx.page == PAGE
        if shown:
            slow_pass(ctx, module, want, last, time.monotonic(), stop)
        stop.wait(SLOW_TICK_SEC)


# ------------------------------------------------------------------ polls


def _read_page():
    """The page poll's read: the decorated sample, or None without the
    module or when sampling raises (written once, see RepeatLog)."""
    with _RT.page_log.watch() as log:
        module, sampler = _RT.module, _RT.sampler
        if module is None or sampler is None:
            log(f"system_resources unavailable: {_RT.error}")
            return None
        try:
            return [decorate(module, m) for m in sampler.sample()]
        except Exception as exc:
            log(f"sample failed: {exc!r}")
            return None


def _store_page(ctx, data):
    st = ctx.state()
    st.fast = data
    metrics = merge(_RT.module, data, st.slow)
    changed = metrics != st.metrics
    st.metrics = metrics
    return changed


def _read_home():
    """The home poll's read: the decorated CPU metric between this pass
    and the last, N/A on the first pass."""
    with _RT.home_log.watch() as log:
        module = _RT.module
        try:
            cur = module.read_cpu_times()
            pct = module.cpu_percent(_RT.cpu_prev, cur)
            _RT.cpu_prev = cur
            return decorate(module, module.metric("cpu", "cpu", "CPU", pct))
        except Exception as exc:
            log(f"CPU read failed: {exc!r}")
            return None


def _store_home(ctx, data):
    st = ctx.state()
    changed = st.cpu != data
    st.cpu = data
    return changed


def _page_shown(ctx):
    return ctx.page == PAGE and bool(ctx.keys)


def _home_shown(ctx):
    """The home screen shows the RSRC button and the module loaded."""
    return (
        ctx.page == "idle"
        and _RT.module is not None
        and ctx.home_keys.get(ctx.plugin_id, -1) >= 0
    )


# ------------------------------------------------------------------ pages


def _keys(geo):
    """BACK on key 0, GEAR on the last key, the metrics between them;
    None under four keys."""
    if geo.total_keys < 4:
        return None
    last = geo.total_keys - 1
    return {"back": 0, "gear": last, "slots": list(range(1, last))}


def _gauge_keys(geo):
    if geo.total_keys < len(gauge.STYLES) + 1:
        return None
    return {"back": 0, "styles": list(range(1, len(gauge.STYLES) + 1))}


def _label(ctx, m):
    """The small text of a gauge: its translated label, and its device
    on a second line when the metric has one, cut to DEVICE_CHARS."""
    label = ctx.t(m.get("label", ""))
    device = m.get("device") or ""
    if device:
        if len(device) > DEVICE_CHARS:
            device = device[: DEVICE_CHARS - 1] + "…"
        label = f"{label}\n{device}"
    return label


def press_action(module, m):
    """What a press on the gauge of metric `m` opens: "fd" (TODO on the
    limit of its process, only once its level is "crit", the alert
    that proposes a higher limit), "power" (the power page, when
    `module` can change the profile), "detail" (the detail page of a
    kind of detail_kinds) or None, a gauge that only shows a value."""
    kind = m.get("kind")
    if kind == "fd":
        red = m.get("available") and m.get("level") == "crit"
        return "fd" if red else None
    if kind == "power":
        return "power" if _can_set_power(module) else None
    if _RT.details is not None and kind in detail_kinds(module):
        return "detail"
    return None


def metric_face(ctx, m, style, pressable=False):
    """The KeyFace of one metric: its gauge in `style` on an empty key,
    with gauge.press_mark when `pressable`. The power profile's text is
    a word (ECO, BAL, PERF): it is translated, the other texts are
    numbers."""
    available = m.get("available")
    value = m.get("text") if available else ctx.t("N/A")
    if available and m.get("kind") == "power" and value:
        value = ctx.t(value)
    level = m.get("level") if available else "na"
    return KeyFace(
        colors.EMPTY,
        "",
        extra_draw=gauge.painter(
            style, m.get("part"), gauge.level_color(level), value or "",
            _label(ctx, m), pressable,
        ),
    )


def _render(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    st = ctx.state()
    metrics = st.metrics or list(PLACEHOLDERS)
    keys, more, first, index, pages = paging(
        len(metrics), k["slots"], st.offset
    )
    st.offset = first
    faces = {
        k["back"]: KeyFace(colors.BACK, ctx.t("BACK")),
        k["gear"]: KeyFace(colors.GEAR, ctx.t("GAUGE"), icon="gear"),
    }
    if more is not None:
        faces[more] = KeyFace(
            colors.MORE, f"{ctx.t('MORE')}\n{index + 1}/{pages}"
        )
    for key, m in zip(keys, metrics[first:]):
        faces[key] = metric_face(
            ctx, m, st.style, press_action(_RT.module, m) is not None
        )
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _handle(ctx, key):
    k = ctx.keys
    if not k or key == k["back"]:
        ctx.home()
        return
    st = ctx.state()
    if key == k["gear"]:
        ctx.goto(GAUGE_PAGE)
        return
    metrics = st.metrics or list(PLACEHOLDERS)
    keys, more, first, _, _ = paging(len(metrics), k["slots"], st.offset)
    if more is not None and key == more:
        st.offset = first + len(keys)
        ctx.render()
        return
    if key in keys and first + keys.index(key) < len(metrics):
        m = metrics[first + keys.index(key)]
        action = press_action(_RT.module, m)
        if action == "fd":
            _open_fd_limit(ctx, m)
        elif action == "power":
            _open_power(ctx)
        elif action == "detail":
            _open_detail(ctx, m.get("kind"))


def todo_python(root):
    """The python of the checkout's tooling venv, the directory that
    conf/python-erplibre-venv names under `root`, as a Path; None when
    the file is unreadable, names something outside the checkout, or
    the venv has no executable bin/python."""
    try:
        name = Path(root).joinpath(*FD_VENV_CONF).read_text(
            encoding="utf-8"
        ).strip()
    except (OSError, UnicodeDecodeError):
        return None
    if not name or "/" in name or name in (".", ".."):
        return None
    python = Path(root) / name / "bin" / "python"
    if python.is_file() and os.access(python, os.X_OK):
        return python
    return None


def fd_limit_argv(root, pid):
    """The argv that opens TODO on the open-files limit of `pid`, run
    from the checkout `root`: todo.py by the venv's python (todo_python),
    else source_todo.sh; None without a checkout or a positive int pid
    (a bool is not one)."""
    if root is None or type(pid) is not int or pid <= 0:
        return None
    python = todo_python(root)
    if python is not None:
        return [
            str(python), "/".join(FD_TODO_REL), FD_LIMIT_COMMAND, str(pid),
        ]
    return ["./" + "/".join(FD_LIMIT_REL), FD_LIMIT_COMMAND, str(pid)]


def _fd_opened(ctx, opened, error):
    """then() of the FD terminal job: OK once a terminal started."""
    if error is not None:
        ctx.flash(False, f"FD terminal failed: {error!r}")
    elif opened is None:
        ctx.flash(
            False, "No terminal found (ptyxis / gnome-terminal / kgx / xterm)"
        )
    else:
        ctx.flash(True)
    ctx.render()


def _open_fd_limit(ctx, m):
    """Open, as a job, a terminal running fd_limit_argv for the pid of
    the FD metric `m`, from paths.REPO_ROOT. Nothing without a pid (the
    gauge is N/A) or a checkout; ERR when the checkout lacks the script
    the argv runs (todo.py, or source_todo.sh without the venv)."""
    root = paths.REPO_ROOT
    argv = fd_limit_argv(root, m.get("pid"))
    if argv is None:
        return
    script = Path(root).joinpath(
        *(FD_LIMIT_REL if argv[0].startswith("./") else FD_TODO_REL)
    )
    if not script.is_file():
        ctx.flash(False, f"{script} missing")
        ctx.render()
        return
    candidates = doctor_client.terminal_candidates(root, argv)
    ctx.run_blocking(
        lambda: doctor_client.open_terminal(candidates, root), _fd_opened
    )


# ------------------------------------------------------------ detail page


def detail_kinds(module):
    """The metric kinds whose gauge opens the detail page: the module's
    DETAIL_KINDS when it has Details too, () otherwise."""
    if module is None or getattr(module, "Details", None) is None:
        return ()
    kinds = getattr(module, "DETAIL_KINDS", None)
    return tuple(kinds) if isinstance(kinds, (tuple, list)) else ()


def make_details(module, root):
    """A Details of `module` for the checkout `root`, or None when the
    module has none or making it raises."""
    cls = getattr(module, "Details", None)
    if cls is None:
        return None
    try:
        return cls(repo_root=str(root))
    except Exception as exc:
        _log(f"Details failed: {exc!r}")
        return None


def _details_ask(name, kind, default):
    """Details.<name>(kind) of the loaded Details, or `default` when
    there is none or it raises."""
    details = _RT.details
    if details is None:
        return default
    try:
        return getattr(details, name)(kind)
    except Exception as exc:
        _log(f"Details.{name}({kind!r}) failed: {exc!r}")
        return default


def detail_sorts(kind):
    """The orders Details offers for `kind`, as a tuple of names."""
    sorts = _details_ask("sorts", kind, ())
    return tuple(sorts) if isinstance(sorts, (tuple, list)) else ()


def default_sort(kind, sorts):
    """The order a detail page opens on: memory for "ram" when offered,
    the first order otherwise, None without any."""
    if not sorts:
        return None
    return "mem" if kind == "ram" and "mem" in sorts else sorts[0]


def read_detail(module, details, kind, sort, commands):
    """(kind, sort, decorated rows) of one Details.read(). The poll
    (loop thread) and a job (its own thread) may both read: _DETAILS_LOCK
    keeps the reads of the CPU times one at a time. They seldom wait on
    it, since the kernel skips the polls of a plugin whose job runs."""
    with _DETAILS_LOCK:
        rows = details.read(kind, sort=sort, commands=commands)
    return kind, sort, [decorate(module, m) for m in rows or []]


def _open_detail(ctx, kind):
    """Show the detail page of `kind` from its first row, in its
    default order. A kind that needs a command is read at once as a
    job; the others by the detail poll, due at the next loop pass, as
    a poll inactive a while is."""
    st = ctx.state()
    sorts = detail_sorts(kind)
    st.detail_kind = kind
    st.detail_sort = default_sort(kind, sorts)
    st.detail_offset = 0
    st.detail_rows = None
    st.detail_command = bool(_details_ask("needs_command", kind, False))
    st.detail_job_at = float("-inf")
    _RT.detail_want = (kind, st.detail_sort)
    ctx.goto(DETAIL_PAGE)
    if st.detail_command:
        _start_detail_job(ctx, time.monotonic())


def _start_detail_job(ctx, now):
    """Read the detail shown as a job, with its commands when the kind
    needs one."""
    st = ctx.state()
    module, details = _RT.module, _RT.details
    if module is None or details is None:
        return
    kind, sort, commands = st.detail_kind, st.detail_sort, st.detail_command
    st.detail_job_at = now
    ctx.run_blocking(
        lambda: read_detail(module, details, kind, sort, commands),
        _detail_then,
    )


def _detail_then(ctx, data, error):
    """then() of a detail job: its rows, unless the page has moved on."""
    if error is not None:
        ctx.log(f"detail read failed: {error!r}")
        return
    if _store_detail(ctx, data):
        ctx.render()


def _detail_tick(ctx, now):
    """The detail page's tick: a new job every DETAIL_JOB_SEC for a
    kind that needs a command (the kernel skips it while one runs)."""
    st = ctx.state()
    if st.detail_command and now - st.detail_job_at >= DETAIL_JOB_SEC:
        _start_detail_job(ctx, now)


def _read_detail_poll():
    """The detail poll's read: (kind, sort, rows) of the kind shown,
    without commands, or None (written once, see RepeatLog)."""
    with _RT.detail_log.watch() as log:
        module, details, want = _RT.module, _RT.details, _RT.detail_want
        if module is None or details is None or want is None:
            return None
        kind, sort = want
        try:
            return read_detail(module, details, kind, sort, False)
        except Exception as exc:
            log(f"detail read failed: {exc!r}")
            return None


def _store_detail(ctx, data):
    """Keep rows read for the kind and order shown; a read made for
    another kind or order (a SORT press, BACK, another gauge) is
    dropped."""
    if data is None:
        return False
    kind, sort, rows = data
    st = ctx.state()
    if (kind, sort) != (st.detail_kind, st.detail_sort):
        return False
    changed = rows != st.detail_rows
    st.detail_rows = rows
    return changed and ctx.page == DETAIL_PAGE


def _detail_shown(ctx):
    """The detail page shows a kind read without a command."""
    st = ctx.state()
    return (
        ctx.page == DETAIL_PAGE
        and bool(ctx.keys)
        and _RT.details is not None
        and not getattr(st, "detail_command", False)
    )


def _detail_keys(geo):
    """BACK on key 0, the rows on the others; the last one is SORT when
    the kind has orders. None under four keys."""
    if geo.total_keys < 4:
        return None
    return {"back": 0, "rest": list(range(1, geo.total_keys))}


def _detail_layout(ctx):
    """(row keys, SORT key or None, orders) of the detail shown."""
    rest = ctx.keys["rest"]
    sorts = detail_sorts(ctx.state().detail_kind)
    if sorts:
        return rest[:-1], rest[-1], sorts
    return rest, None, sorts


def _render_detail(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    st = ctx.state()
    slots, sort_key, _ = _detail_layout(ctx)
    title = DETAIL_TITLES.get(st.detail_kind, str(st.detail_kind).upper())
    faces = {
        k["back"]: KeyFace(colors.BACK, f"{ctx.t('BACK')}\n{ctx.t(title)}")
    }
    if sort_key is not None:
        word = SORT_LABELS.get(st.detail_sort, str(st.detail_sort).upper())
        faces[sort_key] = KeyFace(
            colors.GEAR, f"{ctx.t('SORT')}\n{ctx.t(word)}"
        )
    rows = st.detail_rows or []
    if not rows:
        faces[slots[0]] = KeyFace(colors.GAUGE_NA, ctx.t("N/A"))
    else:
        keys, more, first, index, pages = pager.paging(
            len(rows), slots, st.detail_offset
        )
        st.detail_offset = first
        if more is not None:
            faces[more] = KeyFace(
                colors.MORE, f"{ctx.t('MORE')}\n{index + 1}/{pages}"
            )
        for key, m in zip(keys, rows[first:]):
            faces[key] = metric_face(ctx, m, st.style)
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _handle_detail(ctx, key):
    k = ctx.keys
    if not k:
        ctx.home()
        return
    st = ctx.state()
    if key == k["back"]:
        _RT.detail_want = None
        ctx.goto(PAGE)
        return
    slots, sort_key, sorts = _detail_layout(ctx)
    if sort_key is not None and key == sort_key:
        index = sorts.index(st.detail_sort) if st.detail_sort in sorts else -1
        st.detail_sort = sorts[(index + 1) % len(sorts)]
        st.detail_offset = 0
        _RT.detail_want = (st.detail_kind, st.detail_sort)
        ctx.render()
        _start_detail_job(ctx, time.monotonic())
        return
    rows = st.detail_rows or []
    _, more, _, _, _ = pager.paging(len(rows), slots, st.detail_offset)
    if more is not None and key == more:
        st.detail_offset = pager.next_offset(
            len(rows), slots, st.detail_offset
        )
        ctx.render()


# ------------------------------------------------------------- power page


def _power_metric(ctx):
    """The power metric the slow thread keeps, or None."""
    found = ctx.state().slow.get("power") or []
    return found[0] if found else None


def power_profiles(module, m):
    """The profiles the power page offers: those of the metric `m`, in
    powerprofilesctl's order, else the module's POWER_PROFILES, else
    POWER_PROFILES."""
    names = (m or {}).get("profiles")
    if not names:
        names = getattr(module, "POWER_PROFILES", None) or POWER_PROFILES
    return [str(name) for name in names]


def power_label(module, name):
    """The short English label of profile `name` (module's POWER_SHORT
    first), untranslated."""
    short = getattr(module, "POWER_SHORT", None)
    if not isinstance(short, dict):
        short = POWER_SHORT
    return short.get(name) or POWER_SHORT.get(name) or name.upper()[:6]


def _can_set_power(module):
    return module is not None and all(
        callable(getattr(module, name, None))
        for name in ("power_profile_metric", "set_power_profile")
    )


def _open_power(ctx):
    """Show the power page, when the module can change the profile."""
    if _can_set_power(_RT.module):
        ctx.goto(POWER_PAGE)


def _power_keys(geo):
    """BACK on key 0, a profile on each other key; None under two."""
    if geo.total_keys < 2:
        return None
    return {"back": 0, "slots": list(range(1, geo.total_keys))}


def _render_power(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    m = _power_metric(ctx)
    active = (m or {}).get("state")
    faces = {
        k["back"]: KeyFace(colors.BACK, f"{ctx.t('BACK')}\n{ctx.t('POWER')}")
    }
    for key, name in zip(k["slots"], power_profiles(_RT.module, m)):
        faces[key] = KeyFace(
            colors.GAUGE_CHOSEN if name == active else colors.EMPTY,
            ctx.t(power_label(_RT.module, name)),
        )
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _handle_power(ctx, key):
    k = ctx.keys
    if not k:
        ctx.home()
        return
    if key == k["back"]:
        ctx.goto(PAGE)
        return
    m = _power_metric(ctx)
    names = power_profiles(_RT.module, m)
    if key not in k["slots"] or k["slots"].index(key) >= len(names):
        return
    name = names[k["slots"].index(key)]
    if name == (m or {}).get("state"):
        ctx.goto(PAGE)
        return
    module = _RT.module
    if not _can_set_power(module):
        return
    ctx.run_blocking(lambda: _set_power_job(module, name), _set_power_then)


def _set_power_job(module, name):
    """work() of a profile press: set_power_profile, then the profile
    read again whatever the result: (reason or None, metric or None).
    Runs outside the lock."""
    reason = module.set_power_profile(name)
    return reason, module.power_profile_metric()


def _set_power_then(ctx, result, error):
    """then() of a profile press: the metric read goes to state().slow
    and the page's metrics; OK and the Resources page on success, ERR
    with the reason on the power page otherwise."""
    if error is not None:
        ctx.flash(False, f"power profile failed: {error!r}")
        ctx.render()
        return
    reason, m = result
    st = ctx.state()
    if m is None:
        st.slow.pop("power", None)
    else:
        st.slow["power"] = [decorate(_RT.module, m)]
    if st.fast is not None:
        st.metrics = merge(_RT.module, st.fast, st.slow)
    if reason is not None:
        ctx.flash(False, f"power profile: {reason}")
        ctx.render()
        return
    ctx.flash(True)
    if ctx.page == POWER_PAGE:
        ctx.goto(PAGE)
    else:
        ctx.render()


def _render_gauge(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    chosen = ctx.state().style
    faces = {k["back"]: KeyFace(colors.BACK, ctx.t("BACK"))}
    for key, style in zip(k["styles"], gauge.STYLES):
        faces[key] = KeyFace(
            colors.GAUGE_CHOSEN if style == chosen else colors.EMPTY,
            "",
            extra_draw=gauge.painter(
                style, PREVIEW_PART, colors.GAUGE_WARN,
                f"{round(PREVIEW_PART * 100)}%",
                ctx.t(gauge.STYLE_LABELS[style]),
            ),
        )
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _handle_gauge(ctx, key):
    k = ctx.keys
    if not k:
        ctx.home()
        return
    if key == k["back"]:
        ctx.goto(PAGE)
        return
    if key not in k["styles"]:
        return
    style = gauge.STYLES[k["styles"].index(key)]
    ctx.state().style = style
    data = ctx.settings.load()
    if not isinstance(data, dict):
        data = {}
    data[SETTING] = style
    ctx.settings.save(data)
    ctx.render()


# ------------------------------------------------------------ home button


def _home_face(ctx):
    """RSRC's face: once the CPU share is read, the CPU gauge in the
    style chosen on the GEAR page, valued with the share and labelled
    RSRC, on the button's colour; before that, its icon and RSRC."""
    st = ctx.state()
    cpu = st.cpu
    if cpu and cpu.get("part") is not None:
        return KeyFace(
            colors.RES_TITLE, "",
            extra_draw=gauge.painter(
                st.style, cpu["part"], gauge.level_color(cpu["level"]),
                cpu.get("text") or "", ctx.t("RSRC"),
            ),
        )
    return KeyFace(colors.RES_TITLE, ctx.t("RSRC"), icon="resources")


def _home_press(ctx):
    ctx.state().offset = 0
    ctx.goto(PAGE)


# -------------------------------------------------------- setup, shutdown


def _setup(ctx):
    st = ctx.state()
    st.fast = None
    st.metrics = None
    st.offset = 0
    st.cpu = None
    st.slow = {}
    st.stop = threading.Event()
    st.detail_kind = None
    st.detail_sort = None
    st.detail_offset = 0
    st.detail_rows = None
    st.detail_command = False
    st.detail_job_at = float("-inf")
    data = ctx.settings.load()
    st.style = gauge.style_or_default(
        data.get(SETTING) if isinstance(data, dict) else None
    )
    _RT.reset()
    module, error = load_module(paths.REPO_ROOT)
    if module is None:
        if paths.REPO_ROOT is not None:
            hot_reload.expect(Path(paths.REPO_ROOT).joinpath(*MODULE_REL))
        _RT.error = error
        ctx.log(f"system_resources unavailable: {error}")
        return
    try:
        sampler = module.Sampler(repo_root=str(paths.REPO_ROOT))
    except Exception as exc:
        _RT.error = f"Sampler failed: {exc!r}"
        ctx.log(_RT.error)
        return
    _RT.module, _RT.sampler, _RT.error = module, sampler, None
    _RT.details = make_details(module, paths.REPO_ROOT)
    want = set()
    try:
        if module.has_nvidia():
            want.add("nvidia")
    except Exception as exc:
        ctx.log(f"NVIDIA check failed: {exc!r}")
    if shutil.which("nmcli"):
        want.add("internet")
    if callable(getattr(module, "power_profile_metric", None)) and (
        shutil.which("powerprofilesctl")
    ):
        want.add("power")
    if want:
        threading.Thread(
            target=slow_loop, args=(ctx, module, want, st.stop), daemon=True
        ).start()


def _shutdown(ctx):
    """Ask the slow thread to end; it is not waited for (it takes the
    lock this runs under)."""
    stop = getattr(ctx.state(), "stop", None)
    if stop is not None:
        stop.set()


PLUGIN = Plugin(
    api=PLUGIN_API,
    pages=[
        Page(PAGE, _keys, _render, _handle),
        Page(GAUGE_PAGE, _gauge_keys, _render_gauge, _handle_gauge),
        Page(
            DETAIL_PAGE, _detail_keys, _render_detail, _handle_detail,
            tick=_detail_tick, period=DETAIL_JOB_SEC,
        ),
        Page(POWER_PAGE, _power_keys, _render_power, _handle_power),
    ],
    home_button=HomeButton(100, face=_home_face, press=_home_press),
    polls=[
        Poll(POLL_SEC, _page_shown, _read_page, _store_page),
        Poll(HOME_POLL_SEC, _home_shown, _read_home, _store_home),
        Poll(DETAIL_SEC, _detail_shown, _read_detail_poll, _store_detail),
    ],
    setup=_setup,
    shutdown=_shutdown,
)
