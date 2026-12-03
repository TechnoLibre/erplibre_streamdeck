# Contract between the deck program and ERPLibre

**Contract version: 1.11**

The deck program runs on its own (see `README.md`). ERPLibre also clones
this repository at `script/stream_deck/deck/`, by Google Repo or by
`install_erplibre_home.sh --stream-deck`, installs `requirements.txt` in
its `.venv.streamdeck`, and runs the deck from its installer, its systemd
user unit, its make targets and its TODO menu. The GNOME extension of
ERPLibre Home, a repository of its own, runs the deck's catalog and
shares files with it. This file states what each side relies on in that
case.

`erplibre_streamdeck.CONTRACT_VERSION` carries the same version, and
ERPLibre records the one it was built against in
`script/stream_deck/deck_contract`; the tests of both sides check it. A
MINOR version adds to the contract and keeps everything it stated; a
MAJOR version changes or removes something, and lands on both sides
together.

Paths below are relative to the root of this repository unless they start
with `$`, `~` or `script/`; `script/…` paths are relative to the ERPLibre
checkout.

## Locating ERPLibre

The deck finds the ERPLibre checkout once, at import, in
`erplibre_streamdeck.paths.REPO_ROOT` (`erplibre_root()`):

1. `$ERPLIBRE_ROOT`, when set and not empty, made absolute against the
   current directory; its content is not checked.
2. Otherwise, when the repository root ends with
   `script/stream_deck/deck`, the directory three levels above it: the
   checkout that cloned it there.
3. Otherwise none (`REPO_ROOT` is `None`): the deck runs on its own.

A link to the clone does not count: the location is the one the files
resolve to. Without a checkout, the settings of `streamdeck.conf` are not
read (the defaults apply, with one journal line), the TODO key of the
deck flashes ERR, and key 0 of the controller prints a line.

## What ERPLibre and the extension rely on

1. **Layout.**
   - `erplibre_streamdeck/`: the deck program, a package run as a
     directory, `python erplibre_streamdeck` (`DECK_PROGRAM=tiler`). It
     puts the repository root first on `sys.path`, from any current
     directory.
   - `erplibre_controller.py`: the controller (`DECK_PROGRAM=controller`).
   - `erplibre_streamdeck/plugins/*.py`: the plugins of the repository.
     A plugin is named by its file without `.py`, of the pattern
     `[a-z][a-z0-9_]*`; a file starting with `_` is no plugin. The user
     plugins live in `$XDG_CONFIG_HOME/erplibre-home/deck-plugins/`
     (`~/.config` when unset or empty), named the same way, and replace a
     plugin of the repository with the same name.
   - `deck_lock.py`: the deck lock, standard library only, loaded by its
     path by ERPLibre's TODO status.
   - `requirements.txt`: the packages of the interpreter that runs every
     entry point, at least `streamdeck`, `pyudev`, `Pillow`,
     `opencv-python`, `requests` and `keyboard`.
   - `translator.py`, the speech-to-text module; `translator_doctor.py`
     (`--recommend` prints the name of one ollama model on stdout),
     `translator_test.py` and `translator_stream.py`, which ERPLibre's
     make targets run with the same interpreter.
   - `keyboard_talk.py`, `Assets/` (the controller's images and fonts)
     and `draw_assets.py`.
   - `tests/`, run by `python -m unittest discover -s tests` from the
     repository root.
2. **Deck program command line,** `python erplibre_streamdeck [option]`:
   - no option: takes the deck lock as `tiler`, then runs the deck;
   - `--list-plugins`: one line per plugin the loader finds (`active`,
     `off`, `replaced by user`, `refused` with its reason; `unreadable`
     for a plugin directory it cannot list), exit 0;
   - `--catalog`: one JSON object on stdout, exit 0: `{"format": 1,
     "actions": [<action>], "icons": [<icon>], "models": {<model>:
     {"cols": <integer>, "rows": <integer>, "keys": <integer>}}}`. The
     actions are, sorted, `plugin:<id>` of the plugins loaded with a home
     button and of the plugins `DECK_PLUGINS_OFF` turns off (never
     imported; left out when their file, read without being run, shows no
     home button), then `tiles` and `empty`; an id longer than 64
     characters is left out. The icons are the names of
     `erplibre_streamdeck.ui.icons.ICONS`. The models are every deck with
     a screen the Stream Deck library knows, by USB product id in 4
     lowercase hex digits. What a plugin prints at import goes to stderr;
   - `--preflight`: imports every module of the package and the plugins
     the loader loads, as a start does, then exits 0; an import error
     exits 1 with its traceback on stderr;
   - `-h`, `--help`: the usage, the settings file and the exit codes on
     stdout, exit 0;
   - any other argument, or two of `--list-plugins`, `--catalog` and
     `--preflight`: the usage on stderr, exit 2.

   `--list-plugins`, `--catalog`, `--preflight` and `--help` neither
   open a deck nor
   take the deck lock; `--help` and a bad argument import neither the
   Stream Deck library nor Pillow.

   **Reload.** Without an option, SIGHUP reloads the program: once every
   watched file compiles and `--preflight` exits 0, the deck is reset
   and closed as on SIGTERM and the process execs the same interpreter
   and arguments, keeping its PID, then takes the deck lock again.
   Broken code is journaled and the old code keeps running. A change of
   one of its `.py` files does the same by itself, once the files have
   held still for 1 s, unless `ERPLIBRE_STREAMDECK_HOT_RELOAD` is `0`,
   `off`, `false` or `no`. While no deck is plugged in, the reload waits
   for one. A process started by a reload whose start still fails does
   not exit: it keeps its PID and the lock, journals the error with the
   deck dark, and reloads on the next change or SIGHUP. SIGHUP is
   ignored from the exec until the new process can answer it, and
   `erplibre_home_deck.sh` starts the program with SIGHUP ignored. The
   controller answers SIGHUP with a line on stderr and keeps running.
3. **Controller command line,** `python erplibre_controller.py`: no
   option takes the deck lock as `controller` and drives every deck with
   a screen; `-h` and `--help` print the usage and exit 0, any other
   argument prints it on stderr and exits 2, both before importing cv2,
   Pillow or the Stream Deck library. While it runs, its pid is in
   `$XDG_CACHE_HOME/erplibre-home/controller.pid` (`~/.cache` when
   unset), assigned to the module constant `PIDFILE`; the file is removed
   at exit.
4. **Exit codes.** The systemd unit does not restart 2 and 3.

   | Code | Deck program | Controller |
   | --- | --- | --- |
   | 0 | ended, or `--help`, `--list-plugins`, `--catalog` | ended, or `--help` |
   | 1 | unexpected error, traceback on stderr | the driver cannot probe, or unexpected error |
   | 2 | deck lock held by another program (`deck_lock.BUSY_EXIT`), or bad option | same |
   | 3 | no Stream Deck with a screen (`deck_lock.NO_DECK_EXIT`) | — |
   | 143 | SIGTERM, after the deck is reset | same |

5. **Deck lock.** `deck_lock.lock_path()` is
   `$XDG_RUNTIME_DIR/erplibre-home/deck.lock`, or, without
   `XDG_RUNTIME_DIR`, `erplibre-home-<uid>/deck.lock` in the system
   temporary directory; its directory belongs to the user and is closed
   to the other accounts, or the lock is refused. The holder takes
   an exclusive `flock` on it for its whole life and writes
   `<pid> <program> <start>`, `<start>` being field 22 of
   `/proc/<pid>/stat` (a text without it still reads). `deck_lock.py`
   offers `BUSY_EXIT`, `NO_DECK_EXIT`, `lock_path(environ=None)`,
   `parse_holder(text)`, `holder(path=None)`,
   `holder_running(held, proc="/proc")`, `holder_pids(path=None)`,
   `acquire(program, path=None)` (raises `DeckBusy`),
   `acquire_or_exit(program, path=None)` and `exit_on_sigterm()` (SIGTERM
   raises `SigtermExit(143)`).

   **Hand-over to a game.** `python3 -I deck_lock.py <program> <command>
   [arguments…]`, standard library only, takes the lock as `<program>`
   (`game` for ERPLibre's hand-over), runs the command as a child that
   inherits the lock's descriptor, passes SIGTERM and SIGINT to all its
   descendants (SIGINT spares those in the foreground of their terminal)
   and waits for them, ignores SIGHUP, and exits with the command's code,
   128 + N when signal N killed it; 2 when the deck is held, 1 when the
   lock does not open, 127 or 126 when the command is missing or does not
   run. The deck stays held while a process of the game keeps the
   descriptor. A deck program started inside the game runs under that
   lock, through the inherited descriptor or, without it, when an
   ancestor holds the lock as `game` with the start time the text names
   (`acquire()` then returns `None` and takes the lock over when the game
   gives it back); two deck programs inside one game exclude each other
   through `deck.inner`, next to the lock, the second exiting with
   `BUSY_EXIT` and naming the first.
6. **Settings, `streamdeck.conf`.** At each start the deck reads, through
   ERPLibre's settings library (see What the deck relies on),
   `DECK_PLUGINS_OFF`, the comma-separated ids of the plugins not
   imported, and `DECK_SESSION_REFRESH_SEC`, the period of the session
   pages, from 0.5 to 60, 1 otherwise. `DECK_PROGRAM` and `GAMES` are
   ERPLibre's; the deck ignores them.
7. **Files.** `~` stands for the home directory, whatever the XDG
   variables say, where this list writes it literally.
   - `~/.config/erplibre-home/keymap.json`: read at each start, and when
     the deck comes back; written by the extension only. Format 1:
     `{"format": 1, "revision": <integer>, "layouts": {<model>: {"keys":
     [{"key": <integer>, "action": <action>, "icon": <icon>, "label":
     <text>}]}}}`, at most 16 models, `icon` and `label` optional, a
     label of at most 16 characters without a control character. The deck
     reads it as the extension's contract (item 10 of What ERPLibre
     relies on) writes it, and is the more lenient reader: a missing or
     unreadable file, another `format`, or a model absent gives the
     automatic layout; an invalid entry is skipped. Dials and the touch
     screen are outside format 1; the controller ignores the file.
   - `~/.config/erplibre-home/settings.json` (display style, accessibility,
     `translator_*` keys, `layout_workspaces` and `layout_terminals`,
     the two options of the layout page (booleans, true and false when
     absent), and `resources_gauge`, the gauge style of the
     Resources page: `bar`, `ring` or `line`, any other value reading as
     `bar`) and `layouts.json` (window layouts): the deck's own, each
     replaced atomically. Another program that writes
     `settings.json` reloads it and changes only its own keys.
   - `~/.config/erplibre-home/translator-history.json`: the translator's
     history.
   - `$XDG_STATE_HOME/erplibre-home/` (`~/.local/state` when unset):
     `todo_terminals.json`, the TODO terminals the deck opened, and
     `todo/`, their logs, both written by the deck; `alerts.json`, the
     deck's alert history (format 1: `{"format": 1, "entries":
     [<entry>]}`, the 200 newest, oldest first, an entry being `{"time",
     "severity", "probe_id", "problem_id", "message", "detail",
     "source", "plugin"}`), written by the deck only and replaced
     atomically; `deck_running.json`, the version of the deck program
     running (format 1: `{"format": 1, "contract": "<X.Y>", "commit":
     <sha or null>, "pid": <integer>, "started_at": <epoch seconds>}`,
     `contract` the `CONTRACT_VERSION` the process loaded, `commit` the
     full commit id the clone's HEAD named when it loaded, read without
     git, null when unreadable), written by the deck program only, once
     it holds the deck lock and its code imports, at each start and
     again after each reload (a reload whose import fails leaves the
     previous record), replaced atomically, and removed at a stop; a
     process killed without a stop leaves it, so a reader trusts it only
     while `pid` runs a program whose command line names
     `erplibre_streamdeck`. The GNOME extension reads it to tell the code running from
     the clone on disk; `claude/` and `mpv/`, records the deck reads, as
     the extension's contract states.
8. **Python modules** ERPLibre imports, with the repository root on
   `sys.path`: `erplibre_streamdeck.keymap` (`FORMAT`, `MAX_MODELS`,
   `LABEL_MAX`, `PLUGIN_ID`, `FIXED_ACTIONS`, `Entry`, `load`,
   `layout_for`, `catalog`), `erplibre_streamdeck.paths` (`state_dir`,
   `KEYMAP_FILE`, `SETTINGS_FILE`, `REPO_ROOT`, `DECK_DIR`),
   `erplibre_streamdeck.plugin.Geometry` and
   `erplibre_streamdeck.ui.icons.ICONS`. `erplibre_streamdeck` and
   `erplibre_streamdeck.paths` import only the standard library. The deck
   calls the extension only through `erplibre_streamdeck/dbus.py`
   (`dbus.call("<Method>", …)` with a literal method name) and
   `translator.py`, which ERPLibre's tests read to check those names;
   GNOME Shell's own `org.gnome.Shell.Extensions` service, outside the
   extension's contract, only through `dbus.shell_call`.

## What the deck relies on

1. **From ERPLibre,** under the checkout `REPO_ROOT`:
   - `script/install/erplibre_home_settings.sh`, a bash library that
     reads `$XDG_CONFIG_HOME/erplibre-home/streamdeck.conf` (the last
     `KEY=` line of a key wins), with the functions `deck_plugins_off`
     (one plugin id per line, exit 0) and `deck_session_refresh_sec` (one
     number, exit 0). The deck sources it with `bash`, within 10 s;
     otherwise the defaults apply with one journal line.
     `tests/fixtures/erplibre_home_settings.sh` is the test double of
     these two functions;
   - `script/todo/todo.py` and `.venv.erplibre/bin/activate`, for the TODO
     terminals of the deck; `script/todo/source_todo.sh`, run from the
     checkout, for key 0 of the controller;
   - the make targets `streamdeck_translator_install_*`, which the
     translator's messages name;
   - `script/todo/system_resources.py`, the workstation's metrics, which
     the Resources plugin loads by its path with `REPO_ROOT` appended to
     `sys.path` (standard library only, plus `script.todo` modules of
     the checkout). It names `Sampler(repo_root=…)` with `sample()`, a
     list of metric dicts `{id, kind, label, value, low, high, unit,
     text, available, device}` sorted by `ORDER`, a metric the host lacks
     being absent and one unreadable this time `available` false;
     `fraction(m)`, `level(m)` (`ok`, `warn`, `crit`, `na`), `metric(…)`,
     `sort_metrics(metrics)`, `read_cpu_times()`, `cpu_percent(prev,
     cur)`, `has_nvidia()`, and the two reads that run a command,
     `nvidia_metrics()` (None without nvidia-smi, `[]` on failure) and
     `internet_metric()` (None without nmcli), which the deck calls from
     a thread of its own. Without the file, or when it lacks one of these
     names, the Resources page shows its gauges as N/A and the rest of
     the deck works;
   - `script/todo/erplibre_home_doctor.py`, run with
     `.venv.erplibre/bin/python` from the checkout: `--json` prints the
     catalogue of problems (format `version` 1: `problems`, each with
     `id` and `group` of the pattern `[a-z][a-z0-9_.-]{0,63}`,
     `severity` `broken` or `degraded`, `source`, `title`, `detail`,
     `probe_ok` true, false or null, and its `repairs`, each with `id`,
     `kind`, `label`, `command`, `sudo`, and `uuid`, `method` or `argv`
     by kind); `--repair-command <repair-id>` prints the exact command
     of a terminal repair, exit 0, and exits 2 for any other; and
     `--run-repair <repair-id>`, run inside a terminal the deck opens,
     shows the command, asks before running it and exits 1 when
     declined, 2 when the repair is not a terminal one. `--json` reads
     the journal and calls gdbus and systemctl: the deck runs it every
     minute in a thread, away from the kernel lock. The kinds the deck
     runs are `dbus_install_extension`, `gnome_extension_enable`,
     `extension_hot_exit`, `extension_reload`, `systemctl_user` (verbs
     `start`, `restart`, `reset-failed`) and `terminal`; `manual` is
     shown, never run. The deck runs a repair only from the doctor's
     confirmation page, which a problem of a Surveillance group page
     opens: with the surveillance plugin off, the doctor still probes
     and no repair is reachable from the deck. Without the file the
     Surveillance page shows what the deck records itself, and offers
     no repair;
   - the first line of `.erplibre-semver-version` (the ERPLibre release),
     `.odoo-version` (the Odoo version) and `.erplibre-version` (the
     active version, `odoo<X.Y>_python<version>`, whose `<X.Y>` stands
     for the Odoo version when `.odoo-version` is missing), which the
     Info page shows. A missing file reads N/A.
2. **From the GNOME extension:** the D-Bus object `/org/gnome/Shell/
   Extensions/ERPLibreHome`, interface
   `org.gnome.Shell.Extensions.ERPLibreHome`, on `org.gnome.Shell`, and
   the methods of its contract's table. Without the extension a key that
   needs it flashes ERR; the rest of the deck works. The timers read
   `TrackerStatus` and add with `AddTrackerTimerWithReason`, and the
   Surveillance pages and the doctor's confirmation page open
   `ShowProbeLog` and
   `ShowAlertHistory` (the extension's contract 1.6); with an older
   extension the timers fall back to `ListTrackerTimers` and
   `AddTrackerTimer`, without a reason, and the log windows do not
   open. The Workspaces button and page read `GetWorkspaces`, rename
   with `RenameWorkspace(-1)` and switch with `ActivateWorkspace`
   (the extension's contract 1.7); with an older extension the button
   reads EXT OLD and the page offers no workspace. The tiling page tiles
   with `TileWindow` and draws the focused window over its grid from
   `GetFocusedWindowRect` (the extension's contract 1.8); with an older
   extension it reads `GetFocusedWindowId`, `ListWindows` and
   `GetMonitorGeometry` instead, the primary monitor's work area
   standing for the window's. The Terminals button and pages read
   `ListTerminals`, focus with `FocusWindowById`, rename with
   `RenameTerminal` and colour with `SetTerminalColor` (the extension's
   contract 1.9); with an older extension the button reads EXT OLD and
   the page offers no terminal. With a terminal on a workspace, they
   also read `GetWorkspaces`, for each workspace's `color` and its
   `place` in the layout, which the extension gives from its 1.12 on;
   without `place` the keys show no place, and without an answer they
   take the terminals' own colours. The layout page saves the windows with
   `CaptureLayout` and restores them with `RestoreLayout`, passing its
   two options (the extension's contract 1.10), each window with its
   screen, put back on that screen; with an older extension it saves
   with `ListWindows` and restores with `ApplyLayout`, which always
   moves the windows to their workspaces and reopens no terminal. The
   Info page reads
   the extension's GNOME state, version and directory with
   `gnome-extensions info erplibre-home@technolibre.ca` (item 3), and
   the `**Contract version: X.Y**` line of the `CONTRACT.md` in that
   directory, which it compares with the 1.10 the deck relies on
   (`erplibre_streamdeck.dbus.EXTENSION_CONTRACT`).
3. **From GNOME Shell,** on `org.gnome.Shell.Extensions`, object
   `/org/gnome/Shell/Extensions`: `InstallRemoteExtension(uuid)`, whose
   consent dialog the user answers, and `EnableExtension(uuid)`, both
   only on a repair the user confirmed on the deck. The Info page also
   runs, with a timeout of 5 s and `LC_ALL=C.UTF-8`, `gnome-extensions
   info <uuid>` (the fields `Path:`, `Version:` and `State:`, the state
   among `ACTIVE`, `INACTIVE`, `ERROR`, `OUT OF DATE`, or `ENABLED` and
   `DISABLED` before GNOME 45; a failure that says the extension
   "doesn't exist" reads absent) and `gnome-shell --version` (`GNOME
   Shell <version>`), until it answers once, and `gnome-extensions list
   --details`, with the same timeout and locale: one entry per installed
   extension, separated by a blank line, a line holding its uuid at
   column 0, then indented `Key: value` lines, `Name:` or else
   `Description:` first, among which it reads `Name:`, `Enabled:`
   (`Yes` or `No`) and `State:` (the states above, or a transient one
   such as `ACTIVATING`); a line that is not a known key, such as the
   rest of a multi-line description at column 0, continues the field
   above it, and a missing `Name:` reads as the uuid. An extension
   whose `Path:` holds a `prefs.js` has preferences. On a press on the
   page of one extension, and only then, the deck runs
   `gnome-extensions enable <uuid>`, `gnome-extensions disable <uuid>`
   or `gnome-extensions prefs <uuid>`, with the same timeout and locale,
   an exit status of 0 reading as done; disabling
   `erplibre-home@technolibre.ca`, or a hot reload copy whose uuid
   starts with `erplibre-home-reload-`, takes a second press. Without
   `gnome-extensions` the EXT key shows `?` and the SHELL EXT key N/A,
   without `gnome-shell` the GNOME key shows N/A, and the rest of the
   deck works.

## Changing this contract

A change to anything above updates this file, `CONTRACT_VERSION` and
`CHANGELOG.md` in the same commit. `tests/test_contract.py` checks that
the version agrees, that the entry points and exit codes are the ones
stated, and the rules of Locating ERPLibre.
