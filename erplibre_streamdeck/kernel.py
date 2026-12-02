# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The deck kernel: the page shown, the OK/ERR flash, the dispatch of
keys, renders and ticks to the plugins, and their isolation.

Every plugin call goes through guard(): an exception is written to the
journal once per (plugin, call, error) until that call succeeds again,
and the kernel recovers (flash ERR, home screen, empty key) instead of
dying. A plugin's SystemExit is such an exception; the one a SIGTERM
raises (deck_lock.SigtermExit) is the service's stop and passes.
handle_key, render and step's locked part expect the caller to hold
`lock`; on_key() (the deck's key callback) and loop() take it.
Both also catch what escapes a pass under the plugin id "kernel", so
neither thread dies.

A slow call runs through run_blocking(): a worker thread runs it without
the lock, and the next loop pass hands its result back under the lock.
Until then the plugin is busy: its last pressed key shows "…", and its
presses, polls, page tick and home tick do not reach it; key 0 of its
page still leaves for the home screen.

A plugin's polls (plugin.Poll) feed its renders: read() runs in the loop
thread with the lock released, so a slow process never holds the keys,
and store() keeps the result under the lock.

Every failure the kernel sees goes into the alert book (alerts.py), as
the problem `plugin.<id>` of its plugin: an exception, when the journal
writes it, and an ERR flash that carries a reason (Context.flash). A
reason that reads as the extension's D-Bus object gone (DBUS_FAILURE)
is held DBUS_GRACE_SEC first: the extension's object vanishes for a few
seconds while it reloads, so the failure is recorded only when the
interface is still missing once the delay has passed. A missing method
on a present object is a contract mismatch, recorded at once, and so is
a failure its caller marks without grace (a call to GNOME Shell's own
extension service). Plugins report their own problems by id
(Context.report). The book has its own lock; the loop writes its
history (AlertBook.flush) with the kernel lock released.

A page that declares `holds` and `hold` (plugin.Page) gets long
presses. A press of a key its `holds(ctx, key)` accepts starts a hold
instead of reaching `handle`: the key shows its face with a ring that
fills clockwise from 12 o'clock over HOLD_SEC. A release before then is
the short press, given to `handle` at release time; HOLD_SEC reached
with the key still down calls `hold(ctx, key)` once, and the release
that follows reaches no one. A daemon thread (_hold_runner) advances
the ring under the lock every HOLD_FRAME_SEC, so a loop pass stalled on
a slow call does not freeze it; step() advances it too. A flash, a page
change or a press of another key cancels the hold; the key 0 never
holds. Every other page sees a press as before and never a release."""

import re
import sys
import threading
import time
import traceback
import types
from dataclasses import replace

import deck_lock

from erplibre_streamdeck import alerts as alerts_mod
from erplibre_streamdeck import dbus as dbus_mod
from erplibre_streamdeck import paths
from erplibre_streamdeck.context import Context
from erplibre_streamdeck.plugin import Geometry, KeyFace
from erplibre_streamdeck.ui import colors, render

HOME = "idle"
# How long the OK/ERR feedback stays on the pressed key and its four
# neighbours; key presses are ignored meanwhile.
RESULT_FLASH_SEC = 0.5
# While the extension's D-Bus interface is missing, look for it again
# this often: the service can start before GNOME Shell exports it.
DBUS_RECHECK_SEC = 5.0
# While it is present, look again this often: a hot reload or a
# disabled extension removes it, and the home screen then shows NO EXT.
DBUS_OK_RECHECK_SEC = 30.0
# A failure that reads as the extension's D-Bus object missing waits
# this long before it is recorded, and is dropped when the interface is
# back by then.
DBUS_GRACE_SEC = dbus_mod.GRACE_SEC
# The object gone (GDBus answers UnknownMethod "Object does not exist"
# for an unexported path), or the Shell slow to answer while it reloads
# the extension. gdbus's own errors are English (C.UTF-8); the Shell's
# are in its locale, so an UnknownMethod that quotes the extension's
# object path or interface name reads as the object gone in any
# language. UnknownMethod "No such method", which quotes only the
# method, is not among them.
DBUS_FAILURE = re.compile(
    r"UnknownObject|UnknownInterface|ServiceUnknown|NoReply"
    r"|No such interface|Object does not exist|Timeout was reached"
    r"|Error connecting|extension not found"
    rf"|UnknownMethod\b.*(?:{re.escape(dbus_mod.PATH)}"
    rf"|{re.escape(dbus_mod.IFACE)})",
    re.IGNORECASE,
)
# The history file of the alert book, under paths.state_dir().
ALERTS_FILE = "alerts.json"
# The home screen redraws this often: the mic and the session tiles
# follow the system without a tick of their own.
HOME_REFRESH_SEC = 2.0
LOOP_SEC = 0.3
# A long press: the key held this long calls the page's hold; the ring
# shows HOLD_STEPS frames over it, and the hold thread looks at the
# clock every HOLD_FRAME_SEC, under a frame's length.
HOLD_SEC = 3.0
HOLD_STEPS = 12
HOLD_FRAME_SEC = 0.1


class ErrorLog:
    """Which (plugin, call) last failed with which error."""

    def __init__(self):
        self._last = {}

    def failed(self, plugin_id, what, exc):
        """True when this failure must be written: a new error for this
        call, or the first since it last succeeded."""
        sig = (type(exc).__name__, str(exc))
        if self._last.get((plugin_id, what)) == sig:
            return False
        self._last[(plugin_id, what)] = sig
        return True

    def succeeded(self, plugin_id, what):
        self._last.pop((plugin_id, what), None)


_DEFAULT = object()


class Kernel:
    def __init__(
        self, deck, plugins, settings=None, layout=None, alerts_path=_DEFAULT
    ):
        """`layout`: the keymap.Entry list of the home screen, or None
        for its automatic layout (see home). `alerts_path`: the alert
        history file, paths.state_dir()/ALERTS_FILE by default, None to
        keep it in memory."""
        from erplibre_streamdeck import home

        if alerts_path is _DEFAULT:
            alerts_path = paths.state_dir() / ALERTS_FILE
        self.alerts = alerts_mod.AlertBook(alerts_path)
        # (due, plugin id, reason, severity, detail) of the D-Bus
        # failures in their grace delay, under _held_lock: the loop
        # thread adds to it without the kernel lock when a poll's read
        # raises.
        self._held = []
        self._held_lock = threading.Lock()

        self.deck = deck
        # Read-only deck settings (Context.setting); set before any
        # plugin setup runs.
        self.settings = dict(settings or {})
        rows, cols = deck.key_layout()
        self.geo = Geometry(cols, rows, cols * rows)
        self.lock = threading.Lock()
        self.running = True
        self.page_id = HOME
        self.flash_result = None
        self.flash_time = 0.0
        self.last_press_key = None
        # The hold in progress (token, page_id, owner, key, started,
        # step), None without one; _hold_token numbers them, so a hold
        # thread knows when its hold has ended.
        self.hold = None
        self._hold_token = 0
        # Key -> the KeyFace last painted there by a plugin or the
        # kernel: the hold ring is drawn over it.
        self.faces = {}
        self.dbus = dbus_mod
        self.errors = ErrorLog()
        self._states = {}
        self._contexts = {}
        self._schedule = {}
        # Plugin id -> (page id, key) of the press that started its job.
        self.busy = {}
        # (plugin id, then, result, error) of the jobs that ended: the
        # only kernel state a worker thread touches, under
        # _finished_lock.
        self._finished = []
        self._finished_lock = threading.Lock()
        self.refused = []
        self.plugins = []
        self.pages = {}
        self.page_keys = {}
        self.home = home.Home(self.geo, [], self.guard)
        for lp in self._setup(list(plugins)):
            keys = {}
            for page in lp.plugin.pages:
                ok, value = (
                    self.guard(
                        lp.id, f"page {page.id} keys", page.keys, self.geo
                    )
                    if page.keys
                    else (True, None)
                )
                if not ok:
                    self.refused.append((lp.id, "keys raised"))
                    break
                keys[page.id] = value
            else:
                self.plugins.append(lp)
                for page in lp.plugin.pages:
                    self.pages[page.id] = (lp.id, page)
                    self.page_keys[page.id] = keys[page.id]
        self.home = home.Home(self.geo, self.plugins, self.guard, layout)
        self.dbus_ok = self.dbus.available()
        self._dbus_checked_at = time.monotonic()

    # -- plugin plumbing

    def _setup(self, plugins):
        kept = []
        for lp in plugins:
            if lp.plugin.setup is not None:
                ok, _ = self.guard(
                    lp.id, "setup", lp.plugin.setup, self.ctx(lp.id)
                )
                if not ok:
                    self.refused.append((lp.id, "setup raised"))
                    continue
            kept.append(lp)
        return kept

    def state(self, plugin_id):
        if plugin_id not in self._states:
            self._states[plugin_id] = types.SimpleNamespace()
        return self._states[plugin_id]

    def ctx(self, plugin_id):
        if plugin_id not in self._contexts:
            self._contexts[plugin_id] = Context(self, plugin_id)
        return self._contexts[plugin_id]

    def guard(self, plugin_id, what, fn, *args):
        """Call fn(*args); (True, result), or (False, None) after
        writing the error to the journal (see ErrorLog)."""
        try:
            result = fn(*args)
        except deck_lock.SigtermExit:
            raise
        except (Exception, SystemExit) as exc:
            self._journal(plugin_id, what, exc, traceback.format_exc())
            return False, None
        self.errors.succeeded(plugin_id, what)
        return True, result

    def _journal(self, plugin_id, what, exc, trace):
        """Write `what failed: exc!r` and its traceback, unless ErrorLog
        has already written this failure."""
        if self.errors.failed(plugin_id, what, exc):
            print(
                f"[erplibre-home] {plugin_id}: {what} failed: "
                f"{exc!r}\n{trace}",
                file=sys.stderr,
                flush=True,
            )
            self.record_failure(
                plugin_id, f"{what} failed: {exc!r}", "broken", trace
            )

    # -- alerts

    def record_failure(self, plugin_id, reason, severity="degraded",
                       detail="", grace=True):
        """Record a failure of `plugin_id` as its problem plugin.<id>,
        held FLASH_HOLD_SEC; a D-Bus failure waits its grace delay
        first (settle_held), unless `grace` is False. Never raises: a
        failure to record is only journaled. Safe without the kernel
        lock."""
        if grace and DBUS_FAILURE.search(reason or ""):
            with self._held_lock:
                self._held.append(
                    (time.monotonic() + DBUS_GRACE_SEC, plugin_id, reason,
                     severity, detail)
                )
            return
        self._record(plugin_id, reason, severity, detail)

    def _record(self, plugin_id, reason, severity, detail):
        problem = alerts_mod.plugin_problem(plugin_id)
        if problem is None:
            return
        try:
            self.alerts.report(
                problem, severity, reason, detail, group=problem,
                source="deck", plugin=plugin_id,
                hold=alerts_mod.FLASH_HOLD_SEC, each_message=True,
            )
        except Exception as exc:
            print(
                f"[erplibre-home] kernel: alert not recorded: {exc!r}",
                file=sys.stderr,
                flush=True,
            )

    def report(self, plugin_id, problem_id, severity, message="",
               detail="", group=None, source="deck", title=""):
        """A problem a plugin reports by id (Context.report); True when
        the book changed. Raises ValueError on a bad id or severity."""
        return self.alerts.report(
            problem_id, severity, message, detail, group=group,
            source=source, plugin=plugin_id, title=title,
        )

    def _due_held(self, now):
        """The held failures whose grace delay has ended, taken out."""
        with self._held_lock:
            due = [h for h in self._held if h[0] <= now]
            self._held = [h for h in self._held if h[0] > now]
        return due

    def settle_held(self, due, present, now):
        """Record the held failures `due` unless the interface is
        `present` again; `present` also updates dbus_ok. Under the
        lock; True when the deck must redraw."""
        changed = present != self.dbus_ok
        self.dbus_ok = present
        self._dbus_checked_at = now
        for _, plugin_id, reason, severity, detail in due:
            if present:
                print(
                    f"[erplibre-home] {plugin_id}: within the D-Bus "
                    f"grace delay, not recorded: {reason}",
                    file=sys.stderr,
                    flush=True,
                )
                continue
            self._record(plugin_id, reason, severity, detail)
        return changed

    def paint(self, key, face):
        """Paint a KeyFace; raises what render.set_key raises on a bad
        field (a text that is not a str, a colour PIL refuses). Draws
        nothing once the kernel has stopped."""
        if not self.running:
            return
        self.faces[key] = face
        render.set_key(
            self.deck, key, face.color, face.text, face.icon,
            face.extra_draw,
        )

    # -- pages and flash

    def set_flash(self, ok):
        """Record the OK/ERR flash; it cancels a hold in progress."""
        self.hold = None
        self.flash_result = "ok" if ok else "err"
        self.flash_time = time.monotonic()

    def _flash_live(self):
        return (
            self.flash_result is not None
            and time.monotonic() - self.flash_time < RESULT_FLASH_SEC
        )

    def goto(self, page_id):
        if page_id != HOME and page_id not in self.pages:
            print(
                f"[erplibre-home] kernel: unknown page {page_id}",
                file=sys.stderr,
                flush=True,
            )
            page_id = HOME
        self.hold = None
        self.page_id = page_id
        self.render()

    def render(self):
        if not self.running:
            return
        if self.flash_result:
            if self._flash_live():
                self._render_page()
                self._paint_busy()
                self._overlay_flash()
                return
            self.flash_result = None
        self._render_page()
        self._paint_busy()
        self._paint_hold()

    def _render_page(self):
        if self.page_id not in self.pages:
            self.page_id = HOME
        if self.page_id != HOME:
            owner, page = self.pages[self.page_id]
            ok, _ = self.guard(
                owner, f"page {page.id} render", page.render,
                self.ctx(owner),
            )
            if ok:
                return
            self.page_id = HOME
        self.home.render(self)

    def _overlay_flash(self):
        color = colors.OK if self.flash_result == "ok" else colors.ERR
        label = "OK!" if self.flash_result == "ok" else "ERR"
        if self.last_press_key is None:
            # No key pressed yet (a flash raised by a tick): the whole
            # deck shows it.
            keys = range(self.geo.total_keys)
        else:
            keys = self._key_neighbors(self.last_press_key)
            keys.add(self.last_press_key)
        for k in keys:
            if 0 <= k < self.geo.total_keys:
                render.set_key(self.deck, k, color, label)

    def _key_neighbors(self, key):
        cols, rows = self.geo.cols, self.geo.rows
        if key is None or cols <= 0 or rows <= 0:
            return set()
        col, row = key % cols, key // cols
        out = set()
        for dc, dr in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nc, nr = col + dc, row + dr
            if 0 <= nc < cols and 0 <= nr < rows:
                out.add(nr * cols + nc)
        return out

    def on_key(self, deck, key, pressed):
        """The deck's key callback, run by the StreamDeck reader thread:
        an exception escaping it would end that thread's reads."""
        with self.lock:
            self.guard("kernel", "key callback", self.handle_key, key,
                       pressed)

    def handle_key(self, key, pressed):
        """A press reaches the plugin that owns the key, unless that
        plugin is busy: the press then flashes ERR, except key 0 of a
        page, which the kernel answers by going home. Key 0 is BACK on
        every page, so a long job never holds the deck on its page.
        A key past cols x rows reaches no one: a deck may report its
        touch points as keys after its grid (the Neo's two), and no
        page has a face there. On a page with long presses, a key its
        `holds` accepts starts a hold (see the module docstring); a
        release only ends a hold."""
        if not isinstance(key, int) or not 0 <= key < self.geo.total_keys:
            return
        if not pressed:
            self._release(key)
            return
        if self._flash_live():
            return
        if self.hold is not None:
            # A second key while one is held: the hold ends without
            # firing, its key back to its face.
            held = self.hold.key
            self.hold = None
            self._paint_face(held)
        self.last_press_key = key
        if self.page_id not in self.pages:
            self.page_id = HOME
        if self.page_id == HOME:
            if self.home.owner(key) in self.busy:
                self.set_flash(False)
                self.render()
                return
            self.home.press(self, key)
            return
        owner, page = self.pages[self.page_id]
        if owner not in self.busy and self._start_hold(owner, page, key):
            return
        self._dispatch_page(key)

    def _dispatch_page(self, key):
        """The press of `key` on the page shown: to its handle, or, when
        its plugin is busy, home for key 0 and an ERR flash otherwise. A
        handle that raises flashes ERR and goes home."""
        owner, page = self.pages[self.page_id]
        if owner in self.busy:
            if key == 0:
                self.goto(HOME)
                return
            self.set_flash(False)
            self.render()
            return
        ok, _ = self.guard(
            owner, f"page {page.id} handle", page.handle,
            self.ctx(owner), key,
        )
        if not ok:
            self.set_flash(False)
            self.goto(HOME)

    # -- long presses

    def _start_hold(self, owner, page, key):
        """Start a hold of `key` when the page has long presses and its
        holds(ctx, key) is true; a holds that raises is journaled and
        the press is a short one. True when a hold started."""
        if page.holds is None or page.hold is None or key == 0:
            return False
        ok, wanted = self.guard(
            owner, f"page {page.id} holds", page.holds, self.ctx(owner), key
        )
        if not (ok and wanted):
            return False
        self._hold_token += 1
        token = self._hold_token
        self.hold = types.SimpleNamespace(
            token=token, page_id=self.page_id, owner=owner, key=key,
            started=time.monotonic(), step=0,
        )
        self._paint_hold()
        try:
            threading.Thread(
                target=self._hold_runner, args=(token,), daemon=True
            ).start()
        except RuntimeError as exc:
            # Without the thread, step() still advances the hold.
            self._journal("kernel", "hold thread", exc, "")
        return True

    def _hold_runner(self, token):
        """The hold thread: hold_step under the lock every
        HOLD_FRAME_SEC until hold `token` ends or the kernel stops."""
        while True:
            with self.lock:
                if not self._hold_live(token):
                    return
                self.guard("kernel", "hold step", self.hold_step,
                           time.monotonic())
                if not self._hold_live(token):
                    return
            time.sleep(HOLD_FRAME_SEC)

    def _hold_live(self, token):
        return (
            self.running and self.hold is not None
            and self.hold.token == token
        )

    def hold_step(self, now):
        """Advance the hold in progress to `now`, under the lock: cancel
        it when its page no longer shows, fire it once HOLD_SEC has
        passed, repaint its ring when it reaches another frame."""
        h = self.hold
        if h is None:
            return
        if not self.running or self.page_id != h.page_id:
            self.hold = None
            return
        if now - h.started >= HOLD_SEC:
            self.hold = None
            self._fire_hold(h)
            return
        step = min(HOLD_STEPS - 1, int((now - h.started) / HOLD_SEC
                                       * HOLD_STEPS))
        if step != h.step:
            h.step = step
            self._paint_hold()

    def _release(self, key):
        """The release of `key`: the short press of the key held, or
        its hold when HOLD_SEC has passed and no thread fired it yet.
        Any other release reaches no one."""
        h = self.hold
        if h is None or h.key != key:
            return
        self.hold = None
        if self.page_id != h.page_id or not self.running:
            return
        if time.monotonic() - h.started >= HOLD_SEC:
            self._fire_hold(h)
            return
        self._paint_face(key)
        self.last_press_key = key
        self._dispatch_page(key)

    def _fire_hold(self, h):
        """Call the page's hold for hold `h`, ended: ERR when its plugin
        has become busy; ERR and home when hold raises. The page is
        rendered again unless hold left it."""
        self.last_press_key = h.key
        owner, page = self.pages[h.page_id]
        if owner in self.busy:
            self.set_flash(False)
            self.render()
            return
        ok, _ = self.guard(
            owner, f"page {page.id} hold", page.hold, self.ctx(owner), h.key
        )
        if not ok:
            self.set_flash(False)
            self.goto(HOME)
            return
        if self.page_id == h.page_id:
            self.render()

    def _paint_face(self, key):
        """Paint again the face last painted on `key`, without a ring."""
        face = self.faces.get(key)
        if face is not None and self.running:
            render.set_key(
                self.deck, key, face.color, face.text, face.icon,
                face.extra_draw,
            )

    def _paint_hold(self):
        """Paint the ring of the hold in progress over its key's face;
        the ring itself is not recorded as the key's face."""
        h = self.hold
        if h is None or h.page_id != self.page_id or not self.running:
            return
        face = self.faces.get(h.key, KeyFace(colors.EMPTY, ""))
        ring = render.hold_ring(h.step / HOLD_STEPS)
        inner = face.extra_draw

        def draw(d, w, hh):
            if inner is not None:
                inner(d, w, hh)
            ring(d, w, hh)

        face = replace(face, extra_draw=draw)
        render.set_key(
            self.deck, h.key, face.color, face.text, face.icon,
            face.extra_draw,
        )

    # -- slow actions

    def run_blocking(self, plugin_id, work, then=None):
        """Run work() in a thread, outside the lock; the plugin is busy
        until the next loop pass hands the result to then(ctx, result,
        error) under the lock. Called from a plugin callable, with the
        kernel lock held; it does not take the lock. False (and an ERR
        flash) when the plugin already has a job. A thread that cannot
        start raises here and leaves the plugin free."""
        if plugin_id in self.busy:
            self.set_flash(False)
            self.render()
            return False

        def runner():
            # Every exception reaches the result: a job that ends
            # without queuing would leave its plugin busy for good.
            # The traceback is formatted here, where it is current; the
            # drain journals it under the lock.
            try:
                result, error, trace = work(), None, None
            except BaseException as exc:
                result, error = None, exc
                trace = traceback.format_exc()
            with self._finished_lock:
                self._finished.append(
                    (plugin_id, then, result, error, trace)
                )

        threading.Thread(target=runner, daemon=True).start()
        # The caller holds the lock and drain_jobs() needs it: the job
        # cannot be drained before it is marked busy.
        self.busy[plugin_id] = (self.page_id, self.last_press_key)
        if self.flash_result:
            # A recorded flash, even expired, stays painted until a
            # render; render() clears an expired one and paints "…".
            self.render()
        else:
            self._paint_busy()
        return True

    def _paint_busy(self):
        """Paint "…" on the key of each job started on the page shown;
        on the home screen, only while that key still shows the plugin:
        another home page puts another button there."""
        for plugin_id, (page_id, key) in self.busy.items():
            if key is None or page_id != self.page_id:
                continue
            if page_id == HOME and self.home.owner(key) != plugin_id:
                continue
            self.paint(key, KeyFace(colors.BUSY, "…"))

    def drain_jobs(self):
        """Hand finished jobs to their plugins; True when one ran. Once
        the kernel has stopped, results are dropped. A job that raised
        is journaled first, as "job failed", once until a job of that
        plugin ends without raising (ErrorLog). Without `then`, a
        truthy result without error flashes OK, anything else ERR."""
        with self._finished_lock:
            finished, self._finished = self._finished, []
        for plugin_id, then, result, error, trace in finished:
            self.busy.pop(plugin_id, None)
            if not self.running:
                continue
            if error is None:
                self.errors.succeeded(plugin_id, "job")
            else:
                self._journal(plugin_id, "job", error, trace)
            if then is None:
                self.set_flash(error is None and bool(result))
                self.render()
                continue
            ok, _ = self.guard(
                plugin_id, "job result", then, self.ctx(plugin_id),
                result, error,
            )
            if not ok:
                self.set_flash(False)
                self.render()
        return bool(finished)

    # -- loop

    def recheck_dbus(self, now):
        """Look for the extension again, every DBUS_RECHECK_SEC while it
        is missing and every DBUS_OK_RECHECK_SEC while it is present;
        True when it has just appeared or vanished, so the caller
        redraws."""
        period = DBUS_OK_RECHECK_SEC if self.dbus_ok else DBUS_RECHECK_SEC
        if now - self._dbus_checked_at < period:
            return False
        self._dbus_checked_at = now
        was = self.dbus_ok
        self.dbus_ok = self.dbus.available()
        return self.dbus_ok != was

    def _due(self, name, period, now):
        if now - self._schedule.get(name, 0.0) >= period:
            self._schedule[name] = now
            return True
        return False

    def step(self, now):
        """One loop pass. Under the lock: a recorded flash ends the pass
        (rendered once expired); finished jobs are handed back, and a
        flash they record ends the pass too; the due polls are chosen.
        Outside it: the D-Bus recheck (gdbus may take its 3 s timeout),
        the one that settles the held D-Bus failures, and the polls'
        read(). Under it again: their store(), then the
        page's tick, or on the home screen the due home ticks, with at
        most one render for the polls and the home step together. A
        busy plugin's polls and ticks are skipped."""
        with self.lock:
            self.hold_step(now)
            if self.flash_result:
                if not self._flash_live():
                    self.render()
                return
            self.drain_jobs()
            if self.flash_result:
                return
            due = self._due_polls(now)
            held = self._due_held(now)
        if self.recheck_dbus(now):
            with self.lock:
                self.render()
        if held:
            present = self.dbus.available()
            with self.lock:
                if self.settle_held(held, present, now) and self.running:
                    self.render()
        reads = [
            (lp, i, poll, self.guard(lp.id, f"poll {i} read", poll.read))
            for lp, i, poll in due
        ]
        self.alerts.flush()
        with self.lock:
            # A key press may have flashed, or a shutdown stopped the
            # kernel, while the lock was released.
            if not self.running or self.flash_result:
                return
            want = False
            for lp, i, poll, (ok, data) in reads:
                if not ok:
                    continue
                ok, changed = self.guard(
                    lp.id, f"poll {i} store", poll.store, self.ctx(lp.id),
                    data,
                )
                want = want or bool(ok and changed)
            if self.page_id not in self.pages:
                self.page_id = HOME
            if self.page_id == HOME:
                self._home_step(now, want)
                return
            if want:
                self.render()
            self._page_tick(now)

    def _due_polls(self, now):
        """(plugin, index, poll) of the active polls whose period has
        elapsed; each has its own stamp, so the first pass takes them
        all."""
        due = []
        for lp in self.plugins:
            if lp.id in self.busy:
                continue
            for i, poll in enumerate(lp.plugin.polls):
                ok, active = self.guard(
                    lp.id, f"poll {i} active", poll.active, self.ctx(lp.id)
                )
                if ok and active and self._due(
                    f"poll:{lp.id}:{i}", poll.period, now
                ):
                    due.append((lp, i, poll))
        return due

    def _page_tick(self, now):
        owner, page = self.pages[self.page_id]
        if page.tick is None or owner in self.busy:
            return
        if not self._due(f"page:{page.id}", page.period, now):
            return
        ok, _ = self.guard(
            owner, f"page {page.id} tick", page.tick,
            self.ctx(owner), now,
        )
        if not ok:
            self.goto(HOME)

    def _home_step(self, now, want=False):
        """The due home ticks, then one render when a tick, the polls
        (`want`) or the HOME_REFRESH_SEC refresh asks for it."""
        for lp in self.plugins:
            tick = lp.plugin.home_tick
            if tick is None or lp.id in self.busy:
                continue
            if not self._due(f"home:{lp.id}", lp.plugin.home_period, now):
                continue
            ok, asked = self.guard(
                lp.id, "home tick", tick, self.ctx(lp.id), now
            )
            want = want or bool(ok and asked)
        if self._due("home-refresh", HOME_REFRESH_SEC, now):
            want = True
        if want:
            self.render()

    def loop(self):
        self._schedule.clear()
        while self.running and self.deck.is_open():
            self.guard("kernel", "loop pass", self.step, time.monotonic())
            time.sleep(LOOP_SEC)

    def shutdown(self):
        for lp in self.plugins:
            if lp.plugin.shutdown is not None:
                self.guard(
                    lp.id, "shutdown", lp.plugin.shutdown, self.ctx(lp.id)
                )
        self.alerts.flush(force=True)
