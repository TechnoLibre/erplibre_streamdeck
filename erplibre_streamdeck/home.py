# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The home screen: home buttons, fixtures, and the dashboard.

Home buttons take row 0 in their order, left to right; on a deck of
three rows or more the overflow takes row 1 from column 0. When they
outnumber those keys (the button rows), the home screen has pages
(ui/pager.py): the last key of the button rows is MORE, each page shows
the next buttons on the others, and after the last page comes the
first. A key of the button rows a page leaves free stays empty, so the
dashboard keys are the same on every page. The page shown lives as
long as the Home: a render keeps it, and so does a visit to a plugin's
page, so coming back shows the page of the button pressed. home_keys
and the fixtures follow the page shown: a button of another page has
no key (-1).

Fixtures are then placed in their order, skipping keys already taken.
The dashboard is every other key from row 1 on (from the row after the
button rows when they have pages), in reading order, filled by the
tile providers in their order. A render stores which item each
dashboard key shows, and a tap reads that: it opens what the key
showed. A face whose paint raises leaves its key empty.

A keymap.json layout (keymap.layout_for's entries) replaces the rules
above, without pages: a plugin's home button goes to the key its
"plugin:<id>" entry names, and a plugin the layout does not name gets
no key; fixtures are placed on keys the layout does not name; the
dashboard takes the "tiles" keys, in key order, then every key left,
from key 0. An entry's icon and label replace those of its button's face."""

from dataclasses import dataclass, field, replace

from erplibre_streamdeck.plugin import KeyFace
from erplibre_streamdeck.ui import colors, i18n, pager

EMPTY = KeyFace(colors.EMPTY, "")


@dataclass
class Allocation:
    home_keys: dict = field(default_factory=dict)
    buttons: dict = field(default_factory=dict)
    fixtures: dict = field(default_factory=dict)
    pool: list = field(default_factory=list)
    # Key -> (icon, label) of a layout entry, None for what it keeps.
    faces: dict = field(default_factory=dict)
    # The MORE key, None when the buttons need one page; the first
    # button the page shows, the page index and the page count.
    more: int | None = None
    first: int = 0
    page: int = 0
    pages: int = 1


def _validated_place(fx, geo, home_keys):
    """fx.place's keys as a list of ints, or raise."""
    keys = list(fx.place(geo, home_keys))
    if not all(isinstance(k, int) for k in keys):
        raise TypeError("place must return a list of int keys")
    return keys


def button_rows(geo):
    """The keys home buttons take: row 0, and row 1 on a deck of three
    rows or more."""
    return list(range(geo.cols * (2 if geo.rows >= 3 else 1)))


def _automatic_buttons(geo, with_button, alloc, offset):
    """The buttons of the home page that holds button `offset` (page 0
    for an offset past the end) on button_rows, and MORE when they do
    not fit."""
    keys, more, first, page, pages = pager.paging(
        len(with_button), button_rows(geo), offset
    )
    alloc.more, alloc.first, alloc.page, alloc.pages = (
        more, first, page, pages
    )
    for i, lp in enumerate(with_button):
        at = i - first
        alloc.home_keys[lp.id] = keys[at] if 0 <= at < len(keys) else -1
        if alloc.home_keys[lp.id] >= 0:
            alloc.buttons[keys[at]] = (lp.id, lp.plugin.home_button)


def _laid_out_buttons(geo, with_button, alloc, layout):
    """The buttons of the layout's "plugin:<id>" entries; the keys the
    layout names, and its "tiles" keys in key order. An entry outside
    `geo` is dropped; one of a plugin not in `with_button` keeps its
    key named, so it stays empty."""
    by_id = {lp.id: lp for lp in with_button}
    for lp in with_button:
        alloc.home_keys[lp.id] = -1
    named, tiles = set(), []
    for entry in layout:
        if not 0 <= entry.key < geo.total_keys or entry.key in named:
            continue
        named.add(entry.key)
        if entry.action == "tiles":
            tiles.append(entry.key)
        pid = entry.action.removeprefix("plugin:")
        if pid == entry.action or pid not in by_id:
            continue
        if alloc.home_keys[pid] >= 0:
            continue
        alloc.home_keys[pid] = entry.key
        alloc.buttons[entry.key] = (pid, by_id[pid].plugin.home_button)
        if entry.icon is not None or entry.label is not None:
            alloc.faces[entry.key] = (entry.icon, entry.label)
    return named, sorted(tiles)


def allocate(geo, plugins, guard=None, layout=None, offset=0):
    """Lay out `plugins` on `geo`, by the automatic rules on the home
    page that holds button `offset` or, when `layout` is a list of
    keymap.Entry, by it. With `guard` (kernel.guard's signature) a
    fixture whose place raises is skipped."""
    alloc = Allocation()
    with_button = sorted(
        (lp for lp in plugins if lp.plugin.home_button is not None),
        key=lambda lp: (lp.plugin.home_button.order, lp.id),
    )
    if layout is None:
        _automatic_buttons(geo, with_button, alloc, offset)
        taken, tiles, first_free = set(alloc.buttons), [], geo.cols
        if alloc.more is not None:
            taken.add(alloc.more)
            first_free = len(button_rows(geo))
    else:
        named, tiles = _laid_out_buttons(geo, with_button, alloc, layout)
        taken, first_free = set(named), 0
    fixtures = sorted(
        (
            (fx.order, lp.id, fx)
            for lp in plugins
            for fx in lp.plugin.fixtures
        ),
        key=lambda t: (t[0], t[1]),
    )
    for _, pid, fx in fixtures:
        args = (fx, geo, dict(alloc.home_keys))
        if guard is None:
            keys = _validated_place(*args)
        else:
            ok, keys = guard(pid, "fixture place", _validated_place, *args)
            if not ok:
                continue
        for index, key in enumerate(keys):
            if 0 <= key < geo.total_keys and key not in taken:
                alloc.fixtures[key] = (pid, fx, index)
                taken.add(key)
    alloc.pool = tiles + [
        k for k in range(first_free, geo.total_keys) if k not in taken
    ]
    return alloc


class Home:
    def __init__(self, geo, plugins, guard=None, layout=None):
        self.geo = geo
        self._plugins = list(plugins)
        self._guard = guard
        self._layout = layout
        self._allocate(0)
        self.providers = sorted(
            (
                (tp.order, lp.id, tp)
                for lp in plugins
                for tp in lp.plugin.tiles
            ),
            key=lambda t: (t[0], t[1]),
        )
        self.tile_map = {}

    def _allocate(self, offset):
        alloc = allocate(
            self.geo, self._plugins, self._guard, self._layout, offset
        )
        self.home_keys = alloc.home_keys
        self.buttons = alloc.buttons
        self.fixtures = alloc.fixtures
        self.pool = alloc.pool
        self.faces = alloc.faces
        self.more = alloc.more
        self.first = alloc.first
        self.page = alloc.page
        self.pages = alloc.pages

    def next_page(self):
        """Show the next home page, the first after the last. home_keys
        names every plugin with a home button, on a page or not."""
        self._allocate(
            pager.next_offset(
                len(self.home_keys), button_rows(self.geo), self.first
            )
        )

    def _fill(self, kernel):
        """items() of every provider, every render, even with no free
        key: a provider may prune its own state there."""
        tile_map = {}
        cursor = 0
        for _, pid, tp in self.providers:
            ok, items = kernel.guard(
                pid, "tiles", lambda tp=tp, pid=pid: list(
                    tp.items(kernel.ctx(pid))
                ),
            )
            for item in items if ok else []:
                if cursor >= len(self.pool):
                    break
                tile_map[self.pool[cursor]] = (pid, tp, item)
                cursor += 1
        self.tile_map = tile_map

    def _face(self, kernel, key):
        """(owner plugin id, face) of `key`; "kernel" owns the faces it
        draws itself (NO EXT, empty)."""
        if key in self.buttons:
            pid, button = self.buttons[key]
            ok, face = kernel.guard(
                pid, f"home face {key}", button.face, kernel.ctx(pid)
            )
            if ok and isinstance(face, KeyFace) and key in self.faces:
                icon, label = self.faces[key]
                face = replace(
                    face,
                    icon=face.icon if icon is None else icon,
                    text=face.text if label is None else label,
                )
        elif key in self.fixtures:
            pid, fx, index = self.fixtures[key]
            ok, face = kernel.guard(
                pid, f"fixture face {key}", fx.face, kernel.ctx(pid), key,
                index
            )
        elif key in self.tile_map:
            pid, tp, item = self.tile_map[key]
            ok, face = kernel.guard(
                pid, f"tile face {key}", tp.face, kernel.ctx(pid), item
            )
        elif key == self.more:
            return "kernel", KeyFace(
                colors.MORE,
                f"{i18n.t('MORE')}\n{self.page + 1}/{self.pages}",
            )
        elif key == 0 and not kernel.dbus_ok:
            return "kernel", KeyFace(colors.ERR, i18n.t("NO\nEXT"))
        else:
            return "kernel", EMPTY
        return pid, (face if ok and isinstance(face, KeyFace) else EMPTY)

    def render(self, kernel):
        self._fill(kernel)
        for key in range(self.geo.total_keys):
            pid, face = self._face(kernel, key)
            # One journal entry per key: a provider whose faces fail on
            # one key and paint on the next is not logged every render.
            ok, _ = kernel.guard(
                pid, f"key {key} paint", kernel.paint, key, face
            )
            if not ok:
                kernel.paint(key, EMPTY)

    def owner(self, key):
        """The plugin id of the button, fixture or last-render tile at
        `key`; None for a key no plugin shows."""
        for table in (self.buttons, self.fixtures, self.tile_map):
            if key in table:
                return table[key][0]
        return None

    def press(self, kernel, key):
        """The press of what `key` showed; the callee renders. A press
        that raises flashes ERR. MORE shows the next home page."""
        if key == self.more:
            self.next_page()
            kernel.render()
            return
        if key in self.buttons:
            pid, button = self.buttons[key]
            call = (pid, "home press", button.press, kernel.ctx(pid))
        elif key in self.fixtures:
            pid, fx, index = self.fixtures[key]
            call = (pid, "fixture press", fx.press, kernel.ctx(pid), key,
                    index)
        elif key in self.tile_map:
            pid, tp, item = self.tile_map[key]
            call = (pid, "tile press", tp.press, kernel.ctx(pid), item)
        else:
            return
        ok, _ = kernel.guard(*call)
        if not ok:
            kernel.set_flash(False)
            kernel.render()
