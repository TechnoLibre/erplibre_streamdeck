# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The one object a plugin receives: the deck, the kernel's services,
and the plugin's own state namespace."""

import sys

from erplibre_streamdeck import settings as settings_mod
from erplibre_streamdeck.plugin import KeyFace
from erplibre_streamdeck.ui import i18n, render


class Context:
    def __init__(self, kernel, plugin_id):
        self._kernel = kernel
        self.plugin_id = plugin_id
        self.geo = kernel.geo
        self.dbus = kernel.dbus
        self.settings = settings_mod
        self.style = render.STYLE

    @property
    def page(self):
        """The id of the page shown; "idle" on the home screen."""
        return self._kernel.page_id

    @property
    def keys(self):
        """keys(geo) of the page shown, as computed at start."""
        return self._kernel.page_keys.get(self._kernel.page_id)

    @property
    def home_keys(self):
        """Plugin id -> its home button key on the home page shown, -1
        when that page does not show it."""
        return dict(self._kernel.home.home_keys)

    @property
    def fixture_keys(self):
        """The home screen keys this plugin's fixtures hold, sorted: a
        place a home button or a keymap.json layout took is not one."""
        return sorted(
            key
            for key, (pid, _, _) in self._kernel.home.fixtures.items()
            if pid == self.plugin_id
        )

    def t(self, label):
        return i18n.t(label)

    def set_key(self, key, color, text="", icon=None, extra_draw=None):
        """Paint one key; `color` may be a KeyFace. The kernel keeps the
        face, for the ring of a long press drawn over it."""
        if isinstance(color, KeyFace):
            color, text, icon, extra_draw = (
                color.color, color.text, color.icon, color.extra_draw
            )
        self._kernel.faces[key] = KeyFace(color, text, icon, extra_draw)
        render.set_key(
            self._kernel.deck, key, color, text, icon, extra_draw
        )

    def flash(self, ok, reason=None, grace=True):
        """Record the OK/ERR flash on the last pressed key; a reason for
        a failure goes to the journal and to the alert book, as this
        plugin's problem (Kernel.record_failure). `grace` False records
        it at once even when it reads as the extension's object gone:
        for a failure that is not the extension's D-Bus. Does not
        render."""
        if not ok and reason:
            self.log(reason)
            self._kernel.record_failure(
                self.plugin_id, str(reason), grace=grace
            )
        self._kernel.set_flash(ok)

    def report(self, problem_id, severity="broken", message="", detail="",
               group=None, title="", source="deck"):
        """Open `problem_id` in the alert book, with severity "broken"
        or "degraded", or resolve it with "ok"; True when the book
        changed. A report repeating the open problem only refreshes it.
        `group` names the Surveillance key that carries it (the
        problem id itself by default); `source` is "deck" for what this
        plugin saw, "probe" for what a probe found. Raises ValueError
        on an id outside [a-z][a-z0-9_.-]{0,63} or another severity.
        Does not render."""
        return self._kernel.report(
            self.plugin_id, problem_id, severity, message, detail,
            group, source, title,
        )

    def alerts(self):
        """The alert book as copies: {"open": {id: problem}, "history":
        [entry], newest first, "probed": {group: time}, "revision"}
        (alerts.AlertBook.snapshot)."""
        return self._kernel.alerts.snapshot()

    @property
    def dbus_ok(self):
        """The extension's D-Bus interface was present at the kernel's
        last check."""
        return self._kernel.dbus_ok

    def has_page(self, page_id):
        """A loaded plugin declares page `page_id`, so goto() shows it;
        "idle", the home screen, always is."""
        return page_id == "idle" or page_id in self._kernel.pages

    def goto(self, page_id):
        self._kernel.goto(page_id)

    def home(self):
        self._kernel.goto("idle")

    def render(self):
        self._kernel.render()

    def run_blocking(self, work, then=None):
        """Run work() in a thread, without the lock; the next loop pass
        calls then(ctx, result, error) under it. Called from a plugin
        callable, with the kernel lock held. work() uses only values
        captured before the call, plus `dbus` and `log`. False (and an
        ERR flash) while this plugin already has a job running."""
        return self._kernel.run_blocking(self.plugin_id, work, then)

    def setting(self, name, default=None):
        """A deck setting read at start (`session_refresh_sec`), or
        `default` when the kernel was not given it."""
        return self._kernel.settings.get(name, default)

    def state(self, plugin_id=None):
        return self._kernel.state(plugin_id or self.plugin_id)

    def locked(self):
        """The kernel lock, for a thread the plugin started:
        `with ctx.locked(): ...`. Never from a plugin callable: it
        already runs with the lock held, and the lock is not
        reentrant."""
        return self._kernel.lock

    def log(self, msg):
        print(
            f"[erplibre-home] {self.plugin_id}: {msg}",
            file=sys.stderr,
            flush=True,
        )
