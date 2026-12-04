
# ERPLibre Stream Deck

The deck program of ERPLibre Home for the Elgato Stream Deck: a small
kernel that runs plugin pages (accessibility, Bluetooth, sound, window
layouts, tiling, timers, Claude and mpv sessions, TODO terminals,
terminal windows,
speech-to-text translator, workstation resources, surveillance and
doctor), the classic controller, the deck lock that
lets one program at a time open the deck, and the translator. Every
program adapts to the model plugged in (Mini, Original, MK.2, XL, Plus,
Neo) through `deck.key_layout()`.

It runs on its own, and ERPLibre clones it at `script/stream_deck/deck/`
(see [Inside ERPLibre](#inside-erplibre)). `CONTRACT.md` states what
ERPLibre and the GNOME extension rely on.

## Install

The Stream Deck library talks to the deck through hidapi, and the deck
needs a udev rule to open without root; `wmctrl` serves key 3 of the
controller. Inside ERPLibre, skip this block: `install_erplibre_home.sh
--stream-deck` installs the same packages and manages its own rule,
`70-streamdeck.rules`, which also starts the deck service when a deck is
plugged in. On its own, on Debian and Ubuntu, the rule goes in a file of
its own name, which ERPLibre's installer neither overwrites nor removes:


```bash
sudo apt install -y libudev-dev libusb-1.0-0-dev libhidapi-libusb0 python3-venv wmctrl
sudo tee /etc/udev/rules.d/70-streamdeck-standalone.rules << 'RULES'
SUBSYSTEM=="usb", ATTRS{idVendor}=="0fd9", TAG+="uaccess"
KERNEL=="hidraw*", ATTRS{idVendor}=="0fd9", TAG+="uaccess"
RULES
sudo udevadm control --reload-rules && sudo udevadm trigger
```

Then clone the repository and install its packages in a venv; every
command below runs from the repository root, under that venv:


```bash
git clone https://github.com/TechnoLibre/erplibre_streamdeck.git
cd erplibre_streamdeck
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python erplibre_streamdeck
```


## Controller

### erplibre_controller.py

Main Stream Deck controller for ERPLibre. Handles physical buttons with assigned actions:

| Button | Action |
|--------|--------|
| 0 | Launch ERPLibre's `todo.py` (interactive CLI), inside ERPLibre |
| 1 | Brightness + |
| 2 | Brightness - |
| 3 | Launch `keyboard_talk.py` (keyboard automation) |
| 4 | Reset Stream Deck |
| 5 | Cycle display mode: Animation -> Big image -> Webcam |

Supports the Stream Deck Plus (touchscreen, dials), USB hotplug detection (pyudev), and GIF animations. `-h` and `--help` print the usage and the exit codes (1: driver cannot probe, 2: deck lock held or bad option, 143: SIGTERM), then exit 0; any other argument prints the usage on stderr and exits 2. Neither takes the deck lock nor needs cv2, PIL or the Stream Deck library.


```bash
python erplibre_controller.py
python erplibre_controller.py --help
```


### keyboard_talk.py

Keyboard automation script, key 3 of the controller. Uses `wmctrl` to target a terminal window, then sends an automated key sequence via the `keyboard` library, under `sudo`.


## Deck program

`erplibre_streamdeck/` is the deck program of ERPLibre Home (`DECK_PROGRAM=tiler`, `make streamdeck_erplibre` inside ERPLibre). It is a package run as a directory: a small kernel owns the deck, the lock, the flash, the home screen and the key dispatch, and every feature is a plugin.


```bash
python erplibre_streamdeck
python erplibre_streamdeck --list-plugins
python erplibre_streamdeck --catalog
python erplibre_streamdeck --help
```


`--list-plugins` prints what the loader finds (one line per plugin: `active`, `off`, `replaced by user` or `refused` with its reason; `unreadable` for a plugin directory it cannot list) without opening the deck or taking its lock. `-h` and `--help` print the usage, the settings file and the exit codes (2: deck lock held or bad option, 3: no Stream Deck with a screen, 143: SIGTERM), then exit 0; any other argument prints the usage on stderr and exits 2. Neither takes the lock nor needs the Stream Deck library. `--catalog` prints, as JSON, what a `keymap.json` layout may name (see below); it reads the deck models from the Stream Deck library without opening any deck, and takes no lock. `--preflight` imports every module and plugin a start imports, without the lock or a deck, and exits 0 when all import: the check a hot reload runs. Layout of the package:


```
erplibre_streamdeck/
├── __main__.py   # entry point, --help, --list-plugins / point d'entrée
├── app.py        # build(): settings, plugins, kernel / assemblage
├── kernel.py     # deck, lock, flash, loop, dispatch / noyau
├── home.py       # home screen: buttons, fixtures, tiles / accueil
├── keymap.py     # keymap.json, --catalog / disposition des touches
├── loader.py     # discovery of the plugins / découverte
├── plugin.py     # Plugin, Page, HomeButton, Fixture, TileProvider
├── context.py    # Context, the one object a plugin receives
├── alerts.py     # alert book: open problems, history / alertes
├── hot_reload.py # source watcher, SIGHUP, exec / rechargement à chaud
├── doctor_client.py  # ERPLibre's doctor, run by the deck / docteur
├── probe_log.py  # the extension's log windows / fenêtres de journal
├── paths.py, settings.py, dbus.py
├── ui/           # rendering, colours, gauges, i18n / rendu,
│                 # couleurs, jauges, i18n
└── plugins/      # a11y, bluetooth, claude_sessions, dev_reload,
                  # doctor, info, layouts, mpv_sessions, resources,
                  # sound, surveillance, tiling, timers, todo_terminals,
                  # translate, workspaces
```


### Hot reload

The deck program reloads its own code: when a `.py` file of `erplibre_streamdeck/` (plugins and `ui/` included), of the user plugin directory, or a module it imported from the repository root such as `deck_lock.py` or from the ERPLibre checkout's `script/` such as `script/todo/system_resources.py` changes, it waits until the files have held still for 1 s, compiles the changed files in memory and imports the program once more with `--preflight` (every module and plugin a start imports). When both pass, it shuts the plugins down, resets the deck as on a stop, and replaces itself with the same command (`os.execv`): same PID, so systemd sees neither a stop nor a start, and the deck shows its home screen again. When either fails, the journal says why, once, and the old code keeps running until the next change. If the new code still fails while starting, the process does not exit: it journals the error, leaves the deck dark and reloads as soon as a fixed file has settled. `__pycache__`, files starting with `.` and other suffixes are ignored; data files such as `settings.json` and `keymap.json` are not watched.

SIGHUP does the same after checking every watched file, so the service reloads with:

```bash
systemctl --user reload erplibre-home-streamdeck.service
```

`ERPLIBRE_STREAMDECK_HOT_RELOAD=0` (or `off`, `false`, `no`) in the program's environment turns the file watcher off; SIGHUP still reloads. While no deck is plugged in, a reload waits for the deck to come back. The controller has no hot reload: it answers SIGHUP with a line on stderr and keeps running.


### Turning plugins off

The setting `DECK_PLUGINS_OFF` in `$XDG_CONFIG_HOME/erplibre-home/streamdeck.conf` is a comma-separated list of plugin ids that are not imported. Inside ERPLibre, set it from TODO › ERPLibre Home › Plugins on/off, or by hand; the deck reads it through ERPLibre's settings library (see [Inside ERPLibre](#inside-erplibre)), so on its own it imports every plugin. A plugin that raises on import, has no `PLUGIN`, declares another `api` than `PLUGIN_API`, takes a page id already taken, or fails in `setup` is refused and the others keep running; the journal names the plugin and the reason.


```
DECK_PLUGINS_OFF=bluetooth,translate
```


### Resources page

The RSRC home button opens the workstation's gauges, and shows the CPU share as a gauge in the style GEAR chooses, with its icon until the first read. Key 0 is BACK, the last key GEAR, and every key between them shows one metric, in this order: CPU, RAM, each disk, the network interface of the default route, each disk's IO, CPU temperature, GPU, GPU memory, GPU temperature, Internet connectivity, open file descriptors (FD), power profile, swap, GPU power. A gauge fills between the metric's limits: green under 60 %, orange under 85 %, red above; a temperature is measured against its critical limit, the network against the link speed or, when the link does not tell, the highest rate seen lately. An Intel GPU, which publishes neither its load nor its temperature to the user, shows its frequency against its maximum, "GPU MHz". A metric the host does not have takes no key; one it has but cannot read this time is a grey N/A gauge. When the metrics outnumber the keys, the key before GEAR is MORE: it shows the next ones, and after the last the first again. A gauge whose press opens something carries a white triangle in its upper right corner; a gauge without it only shows its value.

FD is the process of the user running the deck that is nearest its open-files limit: its share of the soft `Max open files` of `/proc/<pid>/limits`, with its name under the label; it reads no other account's processes, so it needs no sudo. It turns orange from 60 % and red from 80 %, when the process should get a higher limit. Only a red FD takes a press: it opens TODO in a terminal on that process's limit, `script/todo/todo.py fd-limit <pid>` by the python of the ERPLibre checkout's tooling venv (`./script/todo/source_todo.sh fd-limit <pid>` while that venv does not exist) (TODO › Execute › System › File descriptors › Limit of a process); raising it with prlimit asks for sudo there. Under 80 % the limit has room, and a green, orange or grey N/A FD does nothing.

A press on CPU, RAM, a disk, a temperature, swap, GPU or GPU memory opens its detail page: BACK, with the subject under it (CPU, RAM, TEMP, SWAP, GPU, DISK), then one gauge per row, drawn like the others, MORE when they do not fit. TEMP lists every temperature the host reports, hottest first, each against its own critical limit; SWAP every swap area and every zram device, a zram that serves as swap once, with the data it holds; DISK every mounted disk; GPU the processes that hold GPU memory, read from the `fdinfo` of their DRM files (only the deck user's own processes are readable), with nvidia-smi's processes as well on an NVIDIA host. CPU and RAM list the busiest processes of every user, at most 24, by CPU share (100 % is one full core) or by memory; the last key, SORT, switches between the two. The CPU share is measured between two reads, so it shows N/A for the first 2 s. The rows are read every 2 s while the page shows; a press on a row does nothing. When the integrated GPU has no memory of its own, GPU MEM sums the memory its clients hold against the RAM.

POWER shows the active power profile of `powerprofilesctl`, ECO, BAL or PERF, on a host that has it, read every 10 s while the page shows. A press opens the profiles, the active one highlighted: a press on another runs `powerprofilesctl set`, flashes OK and returns to the gauges, or flashes ERR with the reason and stays; the active one just returns.

GEAR opens the gauge style: a vertical bar filled from the bottom (the default), a ring, or a thin line along the bottom edge; the choice is `resources_gauge` in `~/.config/erplibre-home/settings.json`.

The metrics come from ERPLibre's `script/todo/system_resources.py`, shared with TODO, read every 2 s while the page shows; it reads `/proc` and `/sys` only. nvidia-smi (every 4 s), `nmcli networking connectivity` (every 30 s) and `powerprofilesctl list` (every 10 s) run in a thread of the plugin, also only while the page shows, and only on a host that has them. On its own, without an ERPLibre checkout, the page shows CPU, RAM, DISK and NET as N/A, and the journal says why once.


### Tiling page

The TILE home button opens a grid in which every key stands for one cell of the work area of the focused window's monitor, labelled `column,row` from `0,0`. Press one corner, then the other: the extension tiles the focused window onto the box they span, out of fullscreen or maximized first, and the deck goes home with OK. Without a press for 5 s the page goes home on its own; the last key counts the seconds left in its lower right corner, from 5, starting again at each press. The keys are striped so the rows and columns read at a glance: counted from 0 as their labels show, an even row is orange, an odd row blue, and an even column the stronger shade of its row's colour. The focused window shows over the grid as a translucent grey, on the part of each key it covers, before the first corner and while the second is picked, outlined in that grey on the selected first corner; it is read every second while the page shows, from the extension's `GetFocusedWindowRect` (its contract 1.8), or, with an older extension, from `GetFocusedWindowId`, `ListWindows` and `GetMonitorGeometry`, which give the primary monitor only. A window whose application refuses a size as small as its box (a minimum size, frequent on the narrow cells of an XL or a Studio) ends larger, kept inside the work area by the extension. Five seconds without a press go home, and the keys a deck reports past its grid, such as a Neo's touch points, do nothing.


### Layout page

The LAYOUT home button opens three window layout slots: SAVE 1-3 record every window, LOAD 1-3 put them back, and DEL 1-3, on a deck of four rows, ask before emptying a slot; on the home screen of a deck of three rows or more, the three keys under LAYOUT load a slot directly. Each window is saved with its screen, identified by its connector (`DP-1`, `HDMI-1`…), and its rectangle on that screen: a load puts it back on that same screen even when the screens were rearranged or plugged into other ports in another order, scales it on a screen of another size, and sends the windows of a screen that is absent to the primary one. Maximized and fullscreen windows get that state back once their rectangle has settled. A filled LOAD key previews its slot: one frame per screen that held a window, laid out as the screens were, with its windows inside.

Two toggles sit beside BACK, kept in `~/.config/erplibre-home/settings.json`: WKSP (`layout_workspaces`, on by default) also puts each window back on its workspace (or on every workspace, as saved); off, the windows stay on the workspaces they are on and only their screen and rectangle change. TERM (`layout_terminals`, off by default) makes a save also record which windows are terminals (ptyxis, GNOME Terminal, Console) and the folder of their shells, best effort, as the extension's terminals menu reads them; a load then reopens each saved terminal that is closed, with its terminal, in that folder, and places it like the others, while a terminal still open is only placed. The deck reads the windows with the extension's `CaptureLayout` and restores them with `RestoreLayout`, passing both options (its contract 1.10); with an older extension it uses `ListWindows` and `ApplyLayout`, which always restore the workspaces and reopen no terminal. A slot saved before the screens were recorded restores its windows at their saved coordinates, and previews them in one frame.


### Workspaces page

The workspace home button shows the label the ERPLibre Home extension puts in the top bar for the active GNOME workspace, with its row or column prefix when the extension shows one (`R2 · Code`), on a dark shade of that workspace's colour under a band of the colour itself; it follows switches and renames within a second. Before the first read it shows WKSP; without the extension, WKSP N/A; with an extension older than its contract 1.7, EXT OLD. Its page has BACK, RENAME, which opens in GNOME Shell the same rename dialog as the extension's workspaces menu, for the active workspace, and one key per workspace in index order, its label on its colour, with that workspace's own row or column prefix when the extension shows one (`R1 · Mail`, `R2 · Code`), the active one lighter and framed; a press switches to that workspace. When the workspaces outnumber the keys, the last key is MORE, and the page opens on the screen that holds the active workspace. The workspaces are read from the extension's `GetWorkspaces` every second, only while the button or the page shows.


### Terminals page

The TERM home button, on a terminal icon, counts the terminal windows (ptyxis, GNOME Terminal, Console) and opens one key per window, in the order of the ERPLibre Home extension: by workspace, windows on every workspace last, then by window. Each key shows, on its first line, the place of the window's workspace in the layout in GNOME Shell's language (`R2C3` on a grid, `C3` on a single row, `R3` on a single column; `L2C3`, `L3` in a French Shell), then the window's name, or its title when it has none, on a dark shade of the workspace's colour (the theme's for a workspace without one) under a band of the window's own colour, or of the workspace's when the window has none; the focused window is lighter and framed. A window on every workspace has no place and keeps its own colour. A tap focuses the window. Holding a key 3 s, while a ring fills around it from 12 o'clock, opens that window's menu: BACK to the list, the window itself on a deck of 8 keys or more (a press focuses it), RENAME, which opens in GNOME Shell the same rename dialog as the extension's terminals menu, NO COLOR, and one key per colour of the extension's palette, the current one framed, MORE paging them on a small deck. A release before 3 s is a tap; another key pressed meanwhile cancels the hold. Both act on the window the key showed when pressed, even when the list has moved since; ERR when that window has closed. Names and colours are the extension's, shared with its terminals menu, and survive a restart of GNOME Shell. Before the first read the button shows TERM; without the extension, TERM N/A; with an extension older than its contract 1.9, EXT OLD. The windows are read from the extension's `ListTerminals` every second, with its `GetWorkspaces` for the workspaces' colours and places (the places from its contract 1.12; an older extension shows none, and a failed read leaves the windows' own colours), only while the button or a terminals page shows; when the window of an open menu closes, the menu goes back to the list.


### Surveillance and doctor

The deck keeps an alert book: the problems open now and the history of the alerts, the 200 newest, kept in `$XDG_STATE_HOME/erplibre-home/alerts.json` across restarts. Two sources fill it. ERPLibre's doctor, `script/todo/erplibre_home_doctor.py --json`, which the deck runs with `.venv.erplibre` in a thread every minute, probes the known problems before any key is pressed (the extension, the tracker, the deck service, the settings, the tools the plugins need), with stable ids shared with TODO › ERPLibre Home › Diagnosis. The deck itself records what goes wrong while it runs: an ERR flash with a reason, an exception of a plugin, and the problems a plugin reports by id, such as the timers plugin with the reason the extension gives for the tracker (`tracker_absent`, `tracker_disabled`, `tracker_error`, `tracker_api_changed`). A failure that reads as the extension's D-Bus object missing is held 10 s and dropped when the object is back by then: a hot reload of the extension removes it for a few seconds. The doctor likewise opens a problem of the extension's D-Bus interface only when a second probe, 10 s later, still finds it. A method missing on a present object is a contract mismatch and is recorded at once.

SURV, a permanent home key (also on the last key of the deck on every home page that does not show its button), is red while a broken problem is open, orange while only degraded ones are. Its page has one key per probe group (extension, tracker, service, settings, tools, translator, hooks, then each plugin that failed): dim when nothing is open, red or orange with the number of open problems otherwise. A group key opens the page of that group: BACK returns to the groups, SHOW (with the group's name below it) opens in the ERPLibre Home extension the log of that group, its open problems with the commands that repair them and its alerts, then one key per open problem, red or orange, MORE paging them on a small deck. A group with nothing open shows ALL OK, or NOT PROBED before its first probe. HIST shows the newest alerts, their age and group, one per key, and opens the whole history in the extension.

The doctor has no key of its own: its repairs are reached from the Surveillance page. A problem key of a group page opens its confirmation page: CANCEL, which returns to the group, the problem (its log), and one key per repair, OK for those the deck runs, the name alone for a manual one, which opens the log. A problem the doctor does not know, such as the failure of a plugin, opens the group's log instead. Nothing runs before OK is pressed. The tracker absent offers two: GNOME's own install dialog for the tracker alone (no sudo), or the whole set of suggested GNOME extensions in a terminal. A repair that needs sudo always runs in a terminal (ptyxis, gnome-terminal, kgx, then xterm) through the doctor's `--run-repair`, which shows the exact command and asks before running it; the password is typed there, never through the deck, and nothing uses pkexec. After a repair the doctor probes again and the deck returns to the group page: a solved problem disappears, one that needs a new session stays orange as RELOGIN. With the surveillance plugin turned off (`DECK_PLUGINS_OFF`) and the doctor on, the doctor still probes, but none of its repairs is reachable from the deck: keep both on to repair.


### Info page

The INFO home button opens what runs: key 0 is BACK, then one key per item, in this order. DECK: the deck's contract version, the short commit of its clone, and HOT while the hot reload watcher runs, so the code of the working tree is the code on the deck; with the watcher off, RESTART in orange once the checkout has moved since the deck started. EXT: the ERPLibre Home extension's GNOME state (ON, OFF, ERROR, OUTDATED, ABSENT), its version and the version of its contract (`v1 c1.10`), dim green when all is well, orange with NEED 1.10 when its contract is older than the one the deck relies on, `c2.0≠1.10` when it has a newer major, or NO D-BUS when its D-Bus object does not answer, red when it does not run. SHELL EXT: every installed GNOME Shell extension, counted: the number ON, then the number in ERROR or OUT OF DATE while enabled in red when there is one, else the number OFF (a turned off extension counts as OFF, whatever its state); orange while one is enabled but not active. A press opens the extensions page: BACK returns to the Info page, then one key per extension, the enabled ones first, then by name, MORE paging them on a small deck; each key shows the extension's name on two lines and its state (ON, OFF, ERROR, OUTDATED, or a short word for a transient state: STARTING, STOPPING, LOADING, REMOVED), dim green when active, grey when disabled, red in error or out of date, orange otherwise. Pressing an extension opens its own page: BACK returns to the list, then the extension's key, ENABLE or DISABLE, and PREFS when the extension has preferences, which opens its preferences window. Each runs `gnome-extensions` and flashes OK or ERR; the page then shows the new state. GNOME shows one preferences window at a time: while another one is open, PREFS brings that window forward instead and reads PREFS OPEN in orange for a few seconds; close it, then press PREFS again. Disabling ERPLibre Home itself cuts the deck's D-Bus features, so its DISABLE asks first: a press turns it into DISABLE SURE? in red, and a second press within 5 s disables; any other key, or the delay, cancels. The page returns to the list once the extension is uninstalled. ERPLIBRE: the checkout's release and Odoo version. GNOME: GNOME Shell's version and the session type. KERNEL, cut to fit a key, UPTIME, and LOAD, the 1-minute load with the CPU count, orange from one runnable task per CPU and red from two. PROBLEMS: the number of problems open in the alert book, coloured like SURV; a press opens the Surveillance page. When the items outnumber the keys, the last key is MORE.

The page reads `gnome-extensions info`, the extension's `CONTRACT.md` and `gnome-extensions list --details` every 5 s while it, the extensions page or an extension's page shows, and `gnome-shell --version` until it answers once, only while the page shows and away from the deck's lock; the commit is read from the clone's `.git` without running git, the rest from `/proc` and the checkout's version files. Before the first read each item shows "…"; what cannot be read shows N/A (`?` for the extension's state without `gnome-extensions`), and the journal says why once.


### Home key layout (`keymap.json`)

Without a layout, the home buttons take row 0 in their order (and row 1 on a deck of three rows or more), and the dashboard every other key from row 1 on. When the buttons outnumber those rows, none is dropped: the last key of the button rows is MORE, with the page and the page count (`MORE 1/2`), and each press shows the next buttons, the first again after the last. The keys a page leaves free in the button rows stay empty, so the dashboard keeps its keys on every page, and coming back from a button's page shows the home page that holds it. A deck whose buttons fit, such as the XL, shows no MORE. The layout shortcuts, three keys of the last row under LAYOUT, show only on a deck of three rows or more: on a two-row deck that row holds the mic and SURV. `~/.config/erplibre-home/keymap.json` replaces that for the deck models it names. The GNOME extension writes it, from a layout Odoo offers and the employee applies; the deck program reads it each time it starts, or its deck comes back. Format 1:


```json
{"format": 1, "revision": 7,
 "layouts": {"0084": {"keys": [
   {"key": 0, "action": "plugin:timers", "icon": "timer", "label": "Timers"},
   {"key": 1, "action": "tiles"},
   {"key": 2, "action": "empty"}]}}}
```


- `layouts`: by USB product id, 4 lowercase hex digits, at most 16 models.
- `keys`: at most the model's key count. `key` is an integer from 0 to the key count minus one, used once. `action` is `plugin:<id>` (that plugin's home button), `tiles` (a dashboard key) or `empty` (a black key). `icon` is a name of `ui/icons.py` `ICONS`, or absent. `label` has at most 16 characters and no control character, or is absent.
- With a layout, it is the home screen: a plugin's home button goes to the key that names it, and a plugin with a home button the layout does not name gets no key. Fixtures (the mic, the layout shortcuts) only take keys the layout does not name. The dashboard takes the `tiles` keys, then every key left. `icon` and `label` replace the icon and the text of the home button; its colour and state stay the plugin's.
- A missing or unreadable file, another `format`, more than 16 models, a model absent, a layout without a `keys` list or with more entries than keys: the automatic layout. An invalid entry is skipped; a `plugin:<id>` of a plugin turned off or absent leaves its key black. Each case is one journal line, ten at most per start, then one line counting the rest.
- Dials and the touch screen of the Stream Deck + are outside format 1; the controller (`DECK_PROGRAM=controller`) ignores the file.

`--catalog` gives what a layout may name on this checkout: `{"format": 1, "actions": [...], "icons": [...], "models": {"0084": {"cols": 4, "rows": 2, "keys": 8}, ...}}`. The actions are, sorted, the loaded plugins with a home button and the plugins turned off by `DECK_PLUGINS_OFF` (listed from their file name without being imported, and left out when their file, read without being run, shows they have no home button: a `PLUGIN = Plugin(...)` with no `home_button`, or `home_button=None`), then `tiles` and `empty`; an id of more than 64 characters, which a layout cannot name, is left out; the models are every deck with a screen the Stream Deck library knows.


### Writing a plugin

A plugin is one `.py` file. Its id is its file stem (`[a-z][a-z0-9_]*`; files starting with `_` are skipped) and it exposes `PLUGIN = Plugin(api=PLUGIN_API, ...)`. Every callable receives a `Context` (`ctx`) and runs with the kernel lock held. This plugin adds a home button and one page with a back key:


```python
from erplibre_streamdeck.plugin import (
    PLUGIN_API, HomeButton, KeyFace, Page, Plugin,
)


def _keys(geo):
    return {"back": 0} if geo.cols >= 2 else None


def _render(ctx):
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, (20, 20, 30))
    ctx.set_key(0, (60, 60, 60), ctx.t("BACK"))


def _handle(ctx, key):
    if key == 0:
        ctx.home()


PLUGIN = Plugin(
    api=PLUGIN_API,
    pages=[Page("hello", _keys, _render, _handle)],
    home_button=HomeButton(
        90,
        face=lambda ctx: KeyFace((30, 90, 60), "HELLO"),
        press=lambda ctx: ctx.goto("hello"),
    ),
)
```


A `Plugin` also takes `fixtures` (keys placed on the home screen), `tiles` (dashboard tiles), `home_tick`, `setup(ctx)` and `shutdown(ctx)`; `plugin.py` documents each. `shutdown` runs with the lock held (without it when a key press still holds it after 5 s): it must not take `ctx.locked()` nor wait for a thread that does. A thread a plugin starts takes the lock with `with ctx.locked():`.

A plugin of the user goes in `$XDG_CONFIG_HOME/erplibre-home/deck-plugins/` (`~/.config/erplibre-home/deck-plugins/` when unset), and replaces a plugin of the repository with the same id. **Trust:** user plugins run inside the deck service with the user's rights, like a shell profile; put there only code you wrote or read.


#### Slow actions, polls and settings

A callable runs with the lock held, so it must not wait on a process. `ctx.run_blocking(work, then=None)` runs `work()` in a thread, without the lock, and returns `True`:

- `work` takes no argument and touches only what it captured before the call, plus `ctx.dbus` and `ctx.log`; never `ctx` itself.
- The pressed key shows "…" while the job runs and the rest of the deck stays usable.
- On the next loop pass, under the lock, the kernel calls `then(ctx, result, error)` (`error` is the exception `work` raised, or `None`). `then` renders itself, like a handler. Without `then`, the kernel flashes OK when `error` is `None` and the result is truthy, ERR otherwise, and renders.
- A plugin has one job at a time: `run_blocking` while one runs returns `False` and flashes ERR. A press that would reach a busy plugin flashes ERR without calling it; key 0 of its page (BACK on most pages) goes home instead. Its polls and ticks wait.
- A job that raises is journaled once, with its traceback, before `then` runs.

`Plugin.polls` is a list of `Poll(period, active, read, store)`. A render reads `ctx.state()` and starts no process; a poll fills that state:

- `active(ctx)` (lock held) says whether the data is needed now, for example because the plugin's page shows.
- `read()` (no lock) runs the processes and returns the data. It never touches `ctx`; a failing `read` keeps the previous data.
- A `read` that writes its own failures wraps its pass in `with repeat_log.watch() as log:`, where `repeat_log = RepeatLog(write, what)` is created once with the module: `log(msg)` records a failure, written once while it repeats on every pass, again when it changes, and `what: recovered` is written on the first pass without failure. A pass that comes more than `RepeatLog.FORGET_SEC` (10 s) after the last one, the poll having been inactive, starts afresh: its failures are written again.
- `store(ctx, data)` (lock held) keeps the data in `ctx.state()` and returns `True` to ask for one render.

`ctx.setting(name, default=None)` reads a deck setting given to the kernel at start (`session_refresh_sec`, from `DECK_SESSION_REFRESH_SEC`), or `default`. A render may run before the first poll ends: set the state in `setup(ctx)`. This plugin runs a job on a key press and shows a counter that a poll refreshes:


```python
import subprocess

from erplibre_streamdeck.plugin import (
    PLUGIN_API, HomeButton, KeyFace, Page, Plugin, Poll,
)


def _setup(ctx):
    ctx.state().lines = 0


def _keys(geo):
    return {"back": 0, "run": 1} if geo.total_keys > 1 else None


def _render(ctx):
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, (20, 20, 30))
    ctx.set_key(0, (60, 60, 60), ctx.t("BACK"))
    ctx.set_key(1, (30, 90, 60), f"RUN\n{ctx.state().lines}")


def _work():
    # no ctx, no lock / ni ctx, ni verrou
    done = subprocess.run(["uptime"], capture_output=True, timeout=5)
    return done.returncode == 0


def _then(ctx, result, error):
    ctx.flash(error is None and result)
    ctx.render()


def _handle(ctx, key):
    if key == 0:
        ctx.home()
    elif key == 1:
        ctx.run_blocking(_work, _then)


def _read():
    done = subprocess.run(["uptime"], capture_output=True, timeout=5)
    return len(done.stdout.splitlines())


def _store(ctx, lines):
    changed = ctx.state().lines != lines
    ctx.state().lines = lines
    return changed


PLUGIN = Plugin(
    api=PLUGIN_API,
    pages=[Page("hello", _keys, _render, _handle)],
    home_button=HomeButton(
        90,
        face=lambda ctx: KeyFace((30, 90, 60), "HELLO"),
        press=lambda ctx: ctx.goto("hello"),
    ),
    polls=[Poll(2.0, lambda ctx: ctx.page == "hello", _read, _store)],
    setup=_setup,
)
```


#### Reporting problems

`ctx.report(problem_id, severity="broken", message="", detail="", group=None)` opens a problem in the deck's alert book, shown on the Surveillance page; `"degraded"` is the milder severity, and `"ok"` resolves the problem. A report that repeats the open problem only refreshes it, so a poll may report on every pass. The id follows `[a-z][a-z0-9_.-]{0,63}`: one of the doctor's catalogue when the problem is one it knows, so its Surveillance group page offers the doctor's repair. `ctx.flash(False, reason)` also records the reason as an alert of the plugin, for 10 minutes; `grace=False` skips the 10 s D-Bus grace delay, for a failure that is not the extension's D-Bus. `ctx.alerts()` reads the book. These are additions to `PLUGIN_API` 1: a plugin that ignores them works as before.

#### Long presses

A page that passes `holds=` and `hold=` to `Page` gets long presses: a press of a key for which `holds(ctx, key)` is true shows a ring that fills around the key, and reaches `handle` only at the release, as a short press; held 3 s (`kernel.HOLD_SEC`), it calls `hold(ctx, key)` once instead, and the release that follows reaches no one. Key 0 never holds; a flash, a page change or another key cancels the hold. A page without them sees a press at once, as before. This too is an addition to `PLUGIN_API` 1.


## Translator

The speech-to-text translator (`translator.py`, its page in the
`translate` plugin, `translator_doctor.py`, `translator_test.py`,
`translator_stream.py`) is described in [TRANSLATOR.md](TRANSLATOR.md).

## Inside ERPLibre

ERPLibre clones this repository at `script/stream_deck/deck/`, installs
`requirements.txt` in its `.venv.streamdeck`, and runs the deck program
as its `erplibre-home-streamdeck` user service. The deck then finds the
ERPLibre checkout three levels up from the clone, or in the variable
`ERPLIBRE_ROOT` when it is set and not empty, and uses these files of
it:

- `script/install/erplibre_home_settings.sh`, which reads
  `DECK_PLUGINS_OFF` and `DECK_SESSION_REFRESH_SEC` in `streamdeck.conf`;
- `script/todo/todo.py` and `.venv.erplibre`, for the TODO terminals;
- `script/todo/source_todo.sh`, for key 0 of the controller.

Without a checkout, the deck runs with the default settings, and the TODO
keys flash ERR. The GNOME extension, a repository of its own
([erplibre-home-gnome-extension](https://github.com/TechnoLibre/erplibre-home-gnome-extension)),
gives the deck the D-Bus methods of window tiling, layouts, timers and
sessions; without it, those keys flash ERR.


## Tests

The tests replace the Stream Deck library, Pillow and every outside
command, and need no deck. The pages are checked against the goldens of
`tests/fixtures/erplibre_streamdeck/`;
`STREAMDECK_GOLDEN=update-from-package` writes them from the run instead.
A golden is JSON with sorted keys and one line per key of a screen, so a
diff shows which key changed at which step.
A few tests run the real program, with the interpreter of
`STREAMDECK_PYTHON` or the one running the tests, and are skipped when it
lacks the Stream Deck library. Outside ERPLibre, the settings library is
replaced by `tests/fixtures/erplibre_home_settings.sh`.

`update-from-package` writes a golden from the package under test, so a
fault of the package lands in the golden as it lands in the output. This
risk is accepted, and the commit is where it is reviewed: a commit that
rewrites goldens lists, in its body, each rewritten golden and the
behaviour change behind it. A golden that changes without a behaviour
change is a bug.


```bash
.venv/bin/python -m unittest discover -s tests
```


## Files


```
├── CONTRACT.md                # What ERPLibre relies on / Ce dont ERPLibre dépend
├── CHANGELOG.md               # Changes / Changements
├── requirements.txt           # Python dependencies / Dépendances Python
├── deck_lock.py               # One deck program at a time / Un programme à la fois
├── erplibre_streamdeck/       # Deck program package (plugins) / Paquet du deck
├── erplibre_controller.py     # Controller / Contrôleur
├── keyboard_talk.py           # Keyboard automation / Automatisation clavier
├── translator*.py             # Speech-to-text / Traducteur vocal
├── Assets/                    # Controller images and fonts / Images et polices
├── draw_assets.py             # Draws the controller images / Dessine les images
└── tests/                     # Unit tests and goldens / Tests et golden
```


## License

AGPL-3.0 — [TechnoLibre](http://www.technolibre.ca), see `LICENSE`.

Third-party files in `Assets/` keep their own license, compatible with
AGPL-3.0: `Assets/ATTRIBUTION.txt` gives each file its license and source.
