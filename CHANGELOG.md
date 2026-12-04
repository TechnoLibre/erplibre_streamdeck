# Changelog

All notable changes to the ERPLibre Stream Deck deck program. Format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The
version that matters to ERPLibre and the GNOME extension is the one of
`CONTRACT.md`, carried by `erplibre_streamdeck.CONTRACT_VERSION`.

## [Unreleased]

### Added
- The press mark of the Resources gauges: a gauge whose press opens
  something (a detail page, the power profiles, TODO on the FD limit)
  carries a white triangle in its upper right corner, drawn by
  `gauge.press_mark`; `press_action` decides both the mark and the
  press.
- The detail pages of the Resources gauges, page `resources_detail`
  of plugin `resources`: a press on a gauge whose kind is in
  `system_resources.DETAIL_KINDS` lists the rows of its `Details`:
  every temperature, every swap and zram, every disk, the processes
  using the GPU with their memory, and the busiest processes by CPU
  share or memory, which SORT switches. BACK carries the subject, MORE
  pages, a row takes no press. A poll reads them every 2 s, /proc and
  /sys only; a kind that needs a command (nvidia-smi) is read as a job,
  every 4 s while it shows. One `Details` per module load keeps the
  CPU times between reads.
- The power profile key of the Resources page: a slow source reading
  `power_profile_metric` every 10 s where powerprofilesctl exists; a
  press opens page `resources_power`, one key per profile (ECO, BAL,
  PERF), whose press runs `set_power_profile` as a job, flashes OK and
  returns to the gauges, or ERR with the reason. An ERPLibre checkout
  without these names shows neither page and its gauges take no
  press, as before.
- The sound device pickers, pages `sound_sink` and `sound_source` of
  plugin `sound`: SINK and SRC on the Sound page open the list of the
  output or input devices of `wpctl status`, instead of switching
  blindly to the next one. BACK (to the Sound page, with OUT or MIC
  under it), then one key per device, named by the words no other
  device of the list has, the default one in green, MORE when they do
  not fit, N/A when wpctl lists none. The lists are read as a job when
  a picker opens, then by a poll every 2 s while it shows. A press on a
  device runs `wpctl set-default <id>` as a job, flashes OK and returns
  to the Sound page with its levels read again; a failure flashes ERR
  with its reason and stays on the picker, with the list read again.
- The FD gauge of the Resources page, kind `fd` of
  `system_resources.py`: the current user's process nearest its
  open-files soft limit, its share in percent and its name, orange from
  60 % and red from 80 % (the metric's own `warn`/`crit`). A press opens
  TODO in a terminal on that process's limit, `script/todo/todo.py
  fd-limit <pid>` by the python of the ERPLibre checkout's tooling venv
  (`./script/todo/source_todo.sh`, which installs first, only while that
  venv does not exist), through doctor_client's terminal launcher, as a
  job; no pid, no terminal.
- The running version record, module `running`:
  `$XDG_STATE_HOME/erplibre-home/deck_running.json` holds the
  `CONTRACT_VERSION` the deck program loaded, the full commit its
  clone's HEAD named then (read without git, module `gitref`, which the
  Info page now shares), its pid and start time. Written once the deck
  lock is held and the code imports, at each start and after each
  reload, replaced atomically, removed at a stop; the extension reads it to tell the
  running code from the clone on disk; contract 1.11.
- The page of one GNOME Shell extension, `info_extension`: a press on
  an extension of the `info_extensions` page opens it, for the
  extension the key showed at the press. BACK returns to the list; the
  extension's key, then ENABLE or DISABLE after its `Enabled:` field,
  then PREFS when its directory holds a `prefs.js`. Each runs
  `gnome-extensions enable|disable|prefs <uuid>` as a job, with a 5 s
  timeout and `LC_ALL=C.UTF-8`, and flashes OK or ERR; enable and
  disable read the list again, so the page shows the new state.
  Disabling ERPLibre Home or one of its hot reload copies
  (`erplibre-home-reload-*`) takes a second press within 5 s, the key
  reading DISABLE SURE? in red meanwhile. The page leaves for the list
  once the extension is no longer listed. The deck now runs these three
  commands; contract 1.9.
- The layout page saves and restores per screen: a save reads the
  extension's `CaptureLayout`, which gives each window its screen
  (connector, index, name, size) and its rectangle on it, and a load
  calls `RestoreLayout`, which puts each window back on its own screen
  even when the screens were rearranged, scales it to a screen of
  another size, sends the windows of an absent screen to the primary
  one, and restores the maximized and fullscreen states. Two toggles
  beside BACK, kept in settings.json and passed with each call: WKSP
  (`layout_workspaces`, on by default, what every load did before)
  also restores the workspaces; TERM (`layout_terminals`, off by
  default) records the terminals' folders and reopens a saved terminal
  that is closed, in its folder. A filled slot previews one frame per
  screen, laid out as the screens were, with its windows. With an
  extension older than its contract 1.10 the page saves with
  `ListWindows` and loads with `ApplyLayout`, as before; a slot saved
  before restores and previews as it did. The deck now relies on the
  extension's contract 1.10 (`dbus.EXTENSION_CONTRACT`); contract 1.7.
- The Terminals button and pages, plugin `terminals`: the TERM home
  button, on the new `terminal` icon, counts the terminal windows and
  opens one key per window, in the extension's order (by workspace,
  then window), its name or title on its colour, the focused one
  framed; a tap focuses it. Holding a key 3 s, while a ring fills
  around it, opens that window's menu; both act on the window the key
  showed when pressed, even if the list moved meanwhile: RENAME (the extension's dialog),
  NO COLOR and the extension's palette, the window itself on a deck of
  8 keys or more. Read every second from the extension's
  `ListTerminals` while shown, renamed with `RenameTerminal`, coloured
  with `SetTerminalColor` (its contract 1.9); with an older extension
  the button reads EXT OLD. The deck now relies on the extension's
  contract 1.9 (`dbus.EXTENSION_CONTRACT`); the catalog gains
  `plugin:terminals` and the `terminal` icon; contract 1.6.
- Long presses, an addition to `PLUGIN_API` 1: a `Page` given `holds`
  and `hold` shows a ring filling around a key held on it and calls
  `hold` once the key has been down 3 s (`kernel.HOLD_SEC`); a release
  before then reaches `handle` as a short press. A thread advances the
  ring, so a loop pass stalled on a slow call does not freeze it. Key 0
  never holds; a flash, a page change or another key cancels the hold.
  Pages without them behave as before.
- The tiling page draws the focused window over its grid: each key the
  window covers, fully or in part, has the covered fraction of its face
  filled with a light grey laid over the key's colour at 55 %, the `c,r`
  label still on top, before the first corner and while the second is
  picked; on the selected first corner, the covered fraction is
  outlined in that grey instead. A poll reads the window every second while the page shows,
  away from the lock, from the extension's `GetFocusedWindowRect` (its
  contract 1.8); an extension that lacks it is read through
  `GetFocusedWindowId`, `ListWindows` and `GetMonitorGeometry`, the
  primary monitor's work area; without an answer no window shows.
  Opening the page and a tile drop the last read. The deck now relies
  on the extension's contract 1.8 (`dbus.EXTENSION_CONTRACT`, which the
  Info page compares); contract 1.5.
- The Info page, plugin `info`, home button INFO (after SURV): BACK,
  then one key per item, MORE paging the items a small deck has no
  room for. DECK shows the deck's contract version, the short commit of
  its clone read from `.git` without running git, and HOT while the hot
  reload watcher runs (RESTART, orange, when the watcher is off and the
  checkout moved since start). EXT shows the extension's GNOME state
  (`gnome-extensions info`), its version and the version of the
  `CONTRACT.md` it ships, coloured like a Surveillance group, with NEED
  1.7 when that contract is older than the 1.7 the deck relies on,
  `c<X.Y> ≠1.7` when it has a newer major, NO D-BUS when its object is
  missing. SHELL EXT counts the installed GNOME Shell extensions
  (`gnome-extensions list --details`): the number ON, then the number
  in ERROR or OUT OF DATE while enabled, red, or else the number OFF
  (a turned off extension counts as OFF whatever its state); orange while
  one is enabled but not active. A press opens the page
  `info_extensions`: BACK, then one key per extension, enabled first
  and then by name, MORE paging them, each with its name and state
  (a transient one in a short word: STARTING, STOPPING, LOADING,
  REMOVED), green, grey (disabled), orange or red; a press on an
  extension opens its own page, `info_extension`. ERPLIBRE shows the checkout's
  release and Odoo version; GNOME, Shell version and session type; KERNEL, UPTIME and
  LOAD (orange from one runnable task per CPU, red from two); PROBLEMS,
  the number open in the alert book, opens the Surveillance page.
  `gnome-extensions info` and `gnome-extensions list --details` run
  every 5 s, `gnome-shell --version` until it answers once, only while
  the Info or the extensions page shows, away from the lock. `Context.has_page()` is added to `PLUGIN_API` 1, and
  `dbus.EXTENSION_CONTRACT` states the extension's contract the deck
  relies on. The deck now relies on the checkout's version files,
  `gnome-extensions info`, `gnome-extensions list --details` and
  `gnome-shell --version`; contract 1.4.
- Hot reload of the deck program, module `hot_reload`: when a `.py`
  file of the package, of the user plugin directory or an imported
  module of the repository root or of the ERPLibre checkout's
  `script/` changes and the files have held still for 1 s, the changed
  files are compiled in memory and the program imported once with
  `--preflight` (every module and plugin a start imports); if both
  pass, the deck is reset as on a stop and the process execs its new
  code under the same PID. Broken code is journaled once and the old
  code keeps running; a reloaded process whose start still fails waits
  for a fix with the deck dark instead of exiting. SIGHUP does the same
  (`systemctl --user reload`) and is ignored across the exec;
  `ERPLIBRE_STREAMDECK_HOT_RELOAD=0` turns the file watcher off. The
  controller now survives a SIGHUP; contract 1.3.
- The Workspaces button and page, plugin `workspaces`: the home button
  shows the active GNOME workspace's top-bar label, row or column
  prefix included, on its colour, read every second from the
  extension's `GetWorkspaces` while it shows. Its page has BACK,
  RENAME, which opens the extension's rename dialog for the active
  workspace (`RenameWorkspace(-1)`), and one key per workspace in its
  colour, showing its `label` (its own row or column prefix included
  when the extension's `workspace-grid-show-line` is on), the active
  one framed, switching there on a press
  (`ActivateWorkspace`); MORE pages through the workspaces a deck has
  no room for. The deck now relies on the extension's contract 1.7;
  contract 1.3. A negative argument of a D-Bus call now follows a
  `--` on gdbus's command line, which otherwise reads it as an option.
  The button and the page show no workspace while the extension's
  interface is missing, rather than the last ones read.
- An alert book in the kernel: the problems open now and the history of
  the alerts, the 200 newest kept in
  `$XDG_STATE_HOME/erplibre-home/alerts.json`. `Context.report()` opens
  or resolves a problem by id and `Context.alerts()` reads the book;
  `Context.flash(False, reason)` and a plugin's exception are recorded
  as alerts of the plugin. A failure that reads as the extension's
  D-Bus object missing is held 10 s and dropped when the object is
  back. `PLUGIN_API` stays 1: these are additions.
- The Surveillance page, plugin `surveillance`, home key SURV (the last
  key when the home rows are full): one key per probe group, dim when
  nothing is open, red or orange otherwise, opening its log in the
  extension (`ShowProbeLog`); HIST lists the recent alerts and opens
  them in the extension (`ShowAlertHistory`).
- The doctor, plugin `doctor`, the engine behind the Surveillance page,
  with no home tile and no page of its own: it runs ERPLibre's
  `erplibre_home_doctor.py --json` every minute, opens and resolves its
  problems in the alert book, and runs their repairs from a
  confirmation page, `doctor_confirm`, which a problem of a Surveillance
  group page opens: GNOME's `InstallRemoteExtension` and
  `EnableExtension`, the extension's `HotExit` and `HotReload`,
  `systemctl --user`, and a terminal running `--run-repair`, which
  shows the command and asks before any sudo. The deck relies on
  `--repair-command` as well; contract 1.2.
- The Resources page, plugin `resources`, home button RSRC: one gauge
  per metric of ERPLibre's `script/todo/system_resources.py` (CPU, RAM,
  disks, network, disk IO, temperatures, GPU, connectivity), coloured
  green, orange or red by its share of its limits, grey N/A when it
  cannot be read; MORE pages through the metrics a deck has no room
  for. GEAR picks the gauge style, vertical bar (default), ring or
  bottom line, kept as `resources_gauge` in `settings.json`; the RSRC
  button draws the CPU share in the same style. nvidia-smi
  and nmcli run in a thread of the plugin, only while the page shows.
  The deck now relies on `system_resources.py` and on
  `erplibre_home_doctor.py` (`--json`, `--run-repair`) of the checkout;
  contract 1.2.
- `deck_lock.py` runs as a command, `python3 -I deck_lock.py <program>
  <command> [arguments…]`: it holds the deck lock while the command and
  every process that inherits the lock run, passes SIGTERM and SIGINT to
  them and exits with the command's code. A deck program started inside
  such a game runs under its lock, and a second one exits with code 2
  (`deck.inner`); contract 1.1. ERPLibre's hand-over from the deck
  service to a game runs it as `game`.
- The deck program, its controller, its lock and its translator as a
  repository of their own, with contract 1.0 (`CONTRACT.md`). ERPLibre
  clones it at `script/stream_deck/deck/`; until then they lived in
  ERPLibre's `script/stream_deck/`, with their tests in its `test/`.
- `ERPLIBRE_ROOT` names the ERPLibre checkout; without it, a clone at
  `script/stream_deck/deck/` finds the checkout three levels up, and any
  other location runs on its own, with the default settings.
- One test runner, `python -m unittest discover -s tests`, for the deck,
  the lock, the entry points, the translator and the contract.
  `tests/fixtures/erplibre_home_settings.sh` stands for ERPLibre's
  settings library outside a checkout; `STREAMDECK_PYTHON` names the
  interpreter of the tests that run the real Stream Deck library.

### Changed
- The FD gauge of the Resources page takes a press only while red
  (80 % of the soft limit, `FD_CRIT`): under that alert the limit has
  room, and a press no longer opens a terminal that offers to change
  it.
- The goldens of `tests/fixtures/erplibre_streamdeck/` put each key of
  a screen and each list that fits in 100 characters on one line,
  through `streamdeck_stubs.golden_dumps`: 2.3 MB instead of 3.8 MB,
  same content.
- The TODO home key is a red grey (`colors.TODO_TITLE`), no longer the
  brown of the TIMER key beside it.
- The doctor's repairs are reached from the Surveillance page, the one
  place that lists the problems. A group key of the Surveillance
  page now opens `surveillance_group`, even with nothing open: BACK;
  SHOW with the group's label (AFFICHER in French), which opens its log
  in the extension (`ShowProbeLog`), what the group key did before;
  then one key per open problem of the group, red or orange, RELOGIN in
  orange after a repair that needs a new session, MORE paging them. A
  group with nothing open reads ALL OK, or NOT PROBED before its first
  probe. A problem the doctor's catalogue describes opens
  `doctor_confirm`, whose CANCEL and finished repairs return to the
  group page; any other problem opens the group's log; contract 1.10.
- A terminal key takes its workspace's colour: its background is a
  shade of that workspace's colour (the theme's for one without), its
  band or focus frame keeps the terminal's own colour, else follows the
  background; a window on every workspace keeps its own colour, as
  before. Its first line shows the workspace's place in the layout,
  `R2C3` on a grid, `C3` or `R3` on a single row or column, in GNOME
  Shell's language (`L2C3`, `L3` in a French Shell), its name wrapped on the two lines below. The terminals
  read the extension's `GetWorkspaces` after `ListTerminals`, only with
  a terminal on a workspace; its `place` comes with the extension's
  contract 1.12, and an older one shows no place. A failed
  `GetWorkspaces` leaves the keys in the terminals' own colours. The
  deck still relies on the extension's contract 1.10; contract 1.8.
- The Info page's EXT key writes an extension contract of a newer
  major as `c<X.Y>≠1.10`, without the space, so the two-digit minor
  still fits a line of the key; for the same reason its French NEED
  label is MIN (`EXIGE 1.10` lost its last digit).
- The French RENAME label is NOMMER: RENOMMER is one pixel wider than a
  72 px key at the label size and lost its edges.
- The tiling page counts down its idle timeout: the last key shows the
  whole seconds left before the page goes home, 5 to 1, in its lower
  right corner, and starts again at each press.
- The tiling grid is striped by the parity of its rows and columns,
  counted from 0 as the `c,r` labels show them: an even row is orange,
  an odd row blue, and an even column the stronger shade of its row's
  colour (`colors.GRID_EVEN_EVEN` to `colors.GRID_ODD_ODD`). The first
  corner keeps `SELECTED`.
- The TIMER home button is green while a tracker timer runs and brown
  otherwise; the home dashboard no longer adds a tile per running
  timer, and the timer page loses CLEAN DASH, which only hid those
  tiles, giving its key back to the timer slots. Off the timer page,
  the 2 s poll repaints only when a timer starts or stops.
- The home screen pages its buttons when they outnumber the button
  rows (row 0, and row 1 on a deck of three rows or more): the last
  key of those rows is MORE with the page and the page count, and
  each press shows the next buttons, the first after the last. A
  button is no longer dropped by its order on a small deck (3x2, 4x2,
  5x3). The dashboard keeps the same keys on every page; the page
  shown survives renders and a visit to a plugin's page, and a new
  kernel starts on the first. `Context.home_keys` and a fixture's
  `place` see the page shown: a button of another page is -1. A deck
  whose buttons fit, the XL among them, is unchanged; a keymap.json
  layout has no pages. The SURV fixture takes the last key before the
  other fixtures (order 5, was 90), so every home page without the
  SURV button shows the alert colour; the layout shortcuts show only
  on a deck of three rows or more, whose last row is not the one
  holding the mic and that fixture.
- The timers read `TrackerStatus` and add with
  `AddTrackerTimerWithReason` (extension contract 1.6): a tracker that
  does not answer shows its reason on the TIMER page in place of NO
  TIMERS, and is reported as that problem; an older extension is read
  as before.
- The translator reports a missing speech-to-text backend or recorder
  as the problem `translator_deps`, and resolves it once a recording
  starts; REC looks for a backend again when it had none.
- The TODO key tries ptyxis first, before gnome-terminal, kgx and xterm.
- The home screen checks the extension's D-Bus interface every 30 s
  while it is present, so NO EXT shows when it goes away.
- `paths.STREAM_DECK_DIR` is now `paths.DECK_DIR`, the repository root;
  `paths.REPO_ROOT` and `paths.SETTINGS_LIB` are `None` without an
  ERPLibre checkout.
- The usage names the programs from the repository root
  (`python erplibre_streamdeck`, `python erplibre_controller.py`).
- Key 3 of the controller runs `keyboard_talk.py` of this repository
  under the controller's interpreter; key 0 runs ERPLibre's
  `script/todo/source_todo.sh` from the checkout, whatever the current
  directory.
- The speech-to-text guide is `TRANSLATOR.md` (formerly `gpt.md`).

### Fixed
- The Resources page loads `system_resources.py` again once it returns:
  a deck started while the ERPLibre checkout lacked it (a branch without
  it) showed N/A until a manual restart, since the hot reload watched
  only modules already imported. A module a plugin expected and could
  not load (`hot_reload.expect()`) is now watched as it was then,
  missing or refused; its appearance or change reloads the deck.
- PREFS on the page of one extension no longer flashes ERR while
  another preferences window is open: GNOME's extension service shows
  one at a time and refuses a second with "Already showing a prefs
  dialog". The deck then focuses that window, found by its wm_class
  `org.gnome.Shell.Extensions` in the extension's `ListWindows`, with
  `FocusWindowById`, the key reads PREFS OPEN in orange for 4 s, and
  one journal line says to close it first. Any other failure still
  flashes ERR.
- A press on a key past the deck's grid (the two touch points a Neo
  reports as keys 8 and 9) reaches no page and leaves the last pressed
  key as it was: on the tiling page it was a row below the grid, and
  the window went past the bottom of the screen. The tiling page also
  ignores such a key itself.
- The TODO session page shows a TODO menu split into sections whole: a
  blank line and a « ── title ── » line inside the numbered block no
  longer end it, so only the entries of the last section showed. A
  menu longer than the item keys pages behind MORE on the last of them
  instead of losing its last entries, and starts again on its first
  page when the menu changes.
- A method an older extension lacks is now recognised whatever the
  Shell's locale (`Reply.lacks`: the D-Bus error name and the method it
  quotes, not the translated message), for Workspaces' EXT OLD and the
  timers' fallback to `AddTrackerTimer`; an UnknownMethod quoting the
  extension's object path or interface reads as the object gone, held
  its grace delay, in any locale too.
- A text argument reaches the extension unchanged: `dbus.call()` passes
  each `str` to gdbus as a GVariant string literal. A bare JSON text
  lost its backslash escapes, and one holding an escaped double quote
  was refused (`ShowProbeLog`, `ApplyLayout`, `SendKeysToWindow`).
- gdbus gets the call's timeout (`--timeout`): GNOME's consent dialog
  of `InstallRemoteExtension` is no longer cut at D-Bus's 25 s default.
  gdbus runs under `LC_ALL=C.UTF-8`, so its errors read the same under
  any locale.
- NEW adds one timer: `AddTrackerTimer` is tried only when the
  extension lacks `AddTrackerTimerWithReason`, not after a timeout.
- On their own, `translator_doctor.py`, `translator_test.py` and
  `translator_stream.py` name the manual steps of `TRANSLATOR.md`, or
  the whisper.cpp model download, instead of ERPLibre's make targets;
  inside a checkout they name the target and the checkout to run it
  from (`translator.install_hint()`).
