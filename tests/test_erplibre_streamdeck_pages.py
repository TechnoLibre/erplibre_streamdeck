#!/usr/bin/env python3
# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Goldens of every deck page, at the four deck geometries.

Each scenario boots the deck program on a `FakeDeck`, in a world of
invented inputs (state files, D-Bus, wpctl, bluetoothctl answers), runs
its steps and compares what every key shows, every command the program
ran and the state files after each step with
`test/fixtures/erplibre_streamdeck/<name>.json`.

`PackagePages` runs the package against the goldens. A deliberate change
of the deck's output rewrites them with
`STREAMDECK_GOLDEN=update-from-package`. A scenario whose page has no
plugin, or a package that lacks a repository plugin, fails.

A page scenario reaches its page with `goto` right after boot, never by a
home press. The `home__*` scenarios pin the passage from the home screen
to each page.
"""

import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import streamdeck_stubs as S  # noqa: E402

S.install()
# One loop pass advances the clock by the kernel's LOOP_SEC.
from erplibre_streamdeck.kernel import LOOP_SEC  # noqa: E402

# Longer than the result flash (0.5 s): a press inside the flash is
# dropped, so `tap` waits this long after each press.
FLASH_GAP = 0.6

TRUE = "(true,)\n"
INTROSPECT_OK = (
    "node /org/gnome/Shell/Extensions/ERPLibreHome {\n"
    "  interface org.gnome.Shell.Extensions.ERPLibreHome {\n"
    "    methods:\n"
    "      TileWindow(in  i grid_cols, ...);\n"
    "  };\n"
    "};\n"
)
INTROSPECT_NOEXT = "node /org/gnome/Shell/Extensions/ERPLibreHome {\n};\n"

TIMERS = [
    {"id": "t1", "name": "Writing docs", "elapsed": 125, "running": True},
    {"id": "t2", "name": "Review notes", "elapsed": 3725, "running": True},
    {"id": "t3", "name": "Paused task", "elapsed": 60, "running": False},
]
TIMERS_CSV = (
    "name,seconds,time\r\n"
    "Writing docs,125,00:02:05\r\n"
    "Review notes,3725,01:02:05\r\n"
    "Paused task,60,00:01:00\r\n"
)
WINDOWS = [
    {"id": "101", "wm_class": "Demo-terminal", "title": "TODO",
     "x": 0, "y": 0, "w": 960, "h": 1080, "stacking": 1},
    {"id": "102", "wm_class": "Demo-browser", "title": "Demo page",
     "x": 960, "y": 0, "w": 960, "h": 540, "stacking": 2},
]
# What CaptureLayout answers: WINDOWS with their screen, and a third
# window on a second screen, right of the first.
SCREEN_A = {"connector": "DP-1", "index": 0, "name": "Demo A",
            "w": 1920, "h": 1080}
SCREEN_B = {"connector": "DP-2", "index": 1, "name": "Demo B",
            "w": 2560, "h": 1440}
CAPTURED = [
    dict(WINDOWS[0], monitor=0, workspace=0, maximized=0, fullscreen=False,
         sticky=False, all_workspaces=False, screen=SCREEN_A,
         rect={"x": 0, "y": 0, "w": 960, "h": 1080}, terminal="ptyxis",
         cwds=["/srv/demo"]),
    dict(WINDOWS[1], monitor=0, workspace=0, maximized=0, fullscreen=False,
         sticky=False, all_workspaces=False, screen=SCREEN_A,
         rect={"x": 960, "y": 0, "w": 960, "h": 540}, terminal=None,
         cwds=[]),
    {"id": "104", "wm_class": "Demo-editor", "title": "Draft",
     "x": 1920, "y": 0, "w": 1280, "h": 1440, "stacking": 3, "monitor": 1,
     "workspace": 1, "maximized": 0, "fullscreen": False, "sticky": False,
     "all_workspaces": False, "screen": SCREEN_B,
     "rect": {"x": 0, "y": 0, "w": 1280, "h": 1440}, "terminal": None,
     "cwds": []},
]
# What layout slot 1 holds before any save: one window, unlike WINDOWS,
# so a save over it shows in the file and the preview.
SAVED_WINDOWS = [
    {"id": "103", "wm_class": "Demo-editor", "title": "Notes",
     "x": 0, "y": 0, "w": 1920, "h": 1080, "stacking": 1},
]
TODO_LOG = (
    "\x1b[1mDemo menu\x1b[0m\r\n"
    "[1] First\r\n"
    "[2] Second\r\n"
    "Select: "
)
WPCTL_STATUS = (
    "Audio\n"
    " ├─ Devices:\n"
    " │      40. Demo Audio Controller            [alsa]\n"
    " │  \n"
    " ├─ Sinks:\n"
    " │  *   48. Demo Analog Stereo               [vol: 0.40]\n"
    " │      52. Demo Headset                     [vol: 0.70]\n"
    " │  \n"
    " ├─ Sources:\n"
    " │  *   49. Demo Analog Mic                  [vol: 0.65 MUTED]\n"
    " │  \n"
    " ├─ Filters:\n"
    " │  \n"
    " └─ Streams:\n"
    "\n"
    "Video\n"
    " ├─ Devices:\n"
)
BT_SHOW = "Controller 00:00:5E:00:53:01 (public)\n\tPowered: {}\n"
BT_PAIRED = (
    "Device 00:00:5E:00:53:10 Demo Headphones\n"
    "Device 00:00:5E:00:53:11 Demo Keyboard\n"
)
BT_CONNECTED = "Device 00:00:5E:00:53:10 Demo Headphones\n"
HISTORY = [
    {"text": "premier essai de dictée", "llm_mode": "off"},
    {"text": "second", "llm_mode": "off"},
]
# Tile colours of the home dashboard: mpv, the four Claude statuses, a
# running timer, a TODO terminal.
DASHBOARD = {
    "2864b4", "2e7d32", "00838f", "d4a017", "c62828", "00a028", "8c5a32",
}
HOME_LABELS = (
    "TILE", "TIMER", "DEV\nRELOAD", "SOUND", "LAYOUT", "A11Y", "BT",
    "TRANSL", "TODO", "WKSP", "SURV", "RSRC", "INFO", "TERM",
)
# Home keys whose press runs as a job (kernel run_blocking).
HOME_JOBS = {"DEV\nRELOAD", "TODO"}

EMPTY = (
    "EMPTY: extension present, no session, no timer, no window, wpctl "
    "fails, bluetooth off, no state file"
)
FULL = (
    "FULL: 1 mpv (pid 1), 2 Claude sessions (awaiting_stop with a "
    "notification, working), 3 timers (2 running), 1 TODO terminal whose "
    "log ends on a 2-item menu, layout slot 1, sink 40 %, source muted, "
    "2 sinks 1 source, bluetooth on with 2 paired 1 connected, 6 "
    "terminal windows (the second focused, two coloured)"
)
NOEXT = "NOEXT: EMPTY, introspect without TileWindow until 11 s"
RESOURCES = (
    "RESOURCES: EMPTY, and the checkout holds the test double of "
    "system_resources (14 metrics, IO of sda N/A, CPU 37 % between two "
    "home reads)"
)
DOCTOR = (
    "DOCTOR: EMPTY, the checkout holds ERPLibre's doctor, whose --json "
    "finds the tracker absent (broken, 2 repairs) and the service run "
    "from another checkout (degraded, 1 repair); TrackerStatus answers "
    "tracker_absent"
)
DOCTOR_EXT = (
    "DOCTOR, and --json also finds the ERPLibre Home extension disabled "
    "(broken, its repair GNOME Shell's EnableExtension, which succeeds); "
    "ShowProbeLog answers true"
)
PLAIN = (
    "EMPTY, then a failure of the timers plugin (group plugin.timers, "
    "no catalogue entry) and a degraded problem demo_plain of group "
    "tools reported by a plugin; no doctor"
)
# The fake doctor's command line, as FakeProcesses records it.
DOCTOR_CMD = (
    "<REPO>/.venv.erplibre/bin/python "
    "<REPO>/script/todo/erplibre_home_doctor.py"
)
TRACKER_UUID = "demo-tracker@example.org"
INFO = (
    "INFO: EMPTY, the extension ACTIVE (version 3, contract 1.10), "
    "gnome-extensions list: 2 enabled and active, 1 disabled, "
    "ERPLibre 0.42.0 on Odoo 17.0, GNOME Shell 47.3 on wayland, kernel "
    "6.1.0-99-demo, up 2 d 7 h, load 0.52 on 4 CPU, deck commit "
    "abc1234, hot reload on, then a failure of the timers plugin"
)
INFO_DEGRADED = (
    "INFO_DEGRADED: NOEXT, gnome-extensions says the extension is "
    "absent and lists one extension in ERROR and one OUT OF DATE, no "
    "gnome-shell, no ERPLibre version file, no .git, hot "
    "reload off, no session type, load 9.10 on 4 CPU"
)
INFO_EXTENSION = (
    "INFO_EXTENSION: INFO, the extensions' directories in the sandbox, "
    "Demo Clock with a prefs.js, gnome-extensions enable, disable and "
    "prefs succeed, and the list read after each shows the new state"
)
INFO_EXTENSIONS = (
    "INFO_EXTENSIONS: INFO, gnome-extensions list: 20 extensions, 13 "
    "enabled and active, one enabled but INACTIVE, one in ERROR, one "
    "OUT OF DATE, one ACTIVATING, the others disabled, one with a name "
    "too long for a key, one without a name and two whose description "
    "goes on at column 0"
)
EXT_INFO = (
    "erplibre-home@technolibre.ca\n"
    "  Name: ERPLibre Home\n"
    "  Path: {path}\n"
    "  Version: 3\n"
    "  Enabled: Yes\n"
    "  State: ACTIVE\n"
)


def ext_list(*entries, root="/srv/demo/extensions"):
    """`gnome-extensions list --details` for `entries` (uuid, name or
    None, enabled, state, and optionally a description, whose lines
    after the first sit at column 0 as the tool prints them), each
    block followed by a blank line, each Path `root`/<uuid>."""
    blocks = []
    for uuid, name, enabled, state, *description in entries:
        lines = [uuid]
        if name:
            lines.append(f"  Name: {name}")
        lines += [
            "  Description: "
            + (description[0] if description else "An invented extension"),
            f"  Path: {root}/{uuid}",
            "  Version: 1",
            f"  Enabled: {'Yes' if enabled else 'No'}",
            f"  State: {state}",
        ]
        blocks.append("\n".join(lines) + "\n")
    return "\n".join(blocks)


EXT_LIST = ext_list(
    ("erplibre-home@technolibre.ca", "ERPLibre Home", True, "ACTIVE"),
    ("clock@demo.invalid", "Demo Clock", True, "ACTIVE"),
    ("panel@demo.invalid", "Demo Panel", False, "INACTIVE"),
)
EXT_LIST_LONG = ext_list(
    ("erplibre-home@technolibre.ca", "ERPLibre Home", True, "ACTIVE"),
    *[(f"on{i:02d}@demo.invalid", f"Demo On {i:02d}", True, "ACTIVE")
      for i in range(12)],
    ("late@demo.invalid", "Demo Late", True, "INACTIVE"),
    ("broken@demo.invalid", "Demo Broken", True, "ERROR"),
    ("old@demo.invalid", "Demo Old", False, "OUT OF DATE",
     "An invented extension\nThat goes on at column 0."),
    ("wake@demo.invalid", "Demo Wake", True, "ACTIVATING"),
    ("long@demo.invalid", "An Extraordinarily Long Demo Name", False,
     "INACTIVE"),
    ("anonymous@demo.invalid", None, False, "INACTIVE"),
    ("zz@demo.invalid", "Zz Off", False, "INACTIVE",
     "An invented extension\n\nEnjoy!"),
)


def workspaces_answer(names, colors, active, prefix=False):
    """The extension's GetWorkspaces answer for workspaces `names` in a
    grid of two fixed rows, each with its place in it; `prefix` puts the
    row before each label."""
    return S.gvariant_string(json.dumps({
        "active": active, "count": len(names),
        "workspaces": [
            {"index": i, "name": name, "color": color,
             "label": f"R{i % 2 + 1} · {name}" if prefix else name,
             "row": i % 2, "col": i // 2,
             "place": f"R{i % 2 + 1}C{i // 2 + 1}"}
            for i, (name, color) in enumerate(zip(names, colors))
        ],
        "layout": {"mode": "grid", "fixed": "rows", "rows": 2,
                   "columns": -(-len(names) // 2), "vertical": True},
        "dynamic": True,
    }))


# Two unnamed workspaces, the first active, in their automatic colours.
WORKSPACES_EMPTY = workspaces_answer(
    ["Workspace 1", "Workspace 2"], ["#62a0ea", "#57e389"], 0
)
# Five workspaces, the second active; the third keeps the theme's colour.
WORKSPACES_FULL = workspaces_answer(
    ["Mail", "Code", "Docs", "Workspace 4", "Music"],
    ["#62a0ea", "#57e389", "", "#ffa348", "#ffffff"], 1, prefix=True,
)
# The extension's palette, as ListTerminals gives it.
TERMINAL_PALETTE = [
    {"name": "Blue", "color": "#62a0ea"},
    {"name": "Green", "color": "#57e389"},
    {"name": "Yellow", "color": "#f8e45c"},
    {"name": "Orange", "color": "#ffa348"},
    {"name": "Red", "color": "#f66151"},
    {"name": "Purple", "color": "#c061cb"},
    {"name": "Brown", "color": "#cdab8f"},
    {"name": "White", "color": "#ffffff"},
]


def terminal(tid, label, color="", focused=False, workspace=0):
    return {"id": tid, "app": "ptyxis", "app_name": "Ptyxis",
            "title": label, "name": "", "label": label, "color": color,
            "workspace": workspace, "monitor": 0, "focused": focused}


def terminals_answer(terminals):
    """The extension's ListTerminals answer for `terminals`."""
    return S.gvariant_string(json.dumps(
        {"palette": TERMINAL_PALETTE, "terminals": terminals}))


# Six terminal windows in the extension's order: two named and coloured,
# the second focused, one long title.
TERMINALS = [
    terminal("12", "Build", "#57e389"),
    terminal("31", "demo: ~/src", focused=True),
    terminal("20", "Logs", "#f66151", workspace=1),
    terminal("45", "a very long terminal title that wraps", workspace=1),
    terminal("46", "notes", workspace=2),
    terminal("7", "Console", workspace=None),
]
TERMINALS_OLD = (
    "GDBus.Error:org.freedesktop.DBus.Error.UnknownMethod: No such method "
    "\u201cListTerminals\u201d"
)
WORKSPACES_OLD = (
    "GDBus.Error:org.freedesktop.DBus.Error.UnknownMethod: No such method "
    "\u201cGetWorkspaces\u201d"
)

# GetFocusedWindowRect without a focused window.
NO_FOCUS = S.gvariant_string(json.dumps({"ok": False}))
# A window over the left 1100 px and the rows from y 200 to 700 of a
# 1920 x 1048 work area under a 32 px top bar: it covers some keys in
# full, others in part, on every geometry.
FOCUS_RECT = {
    "ok": True, "id": "101",
    "window": {"x": 0, "y": 200, "width": 1100, "height": 500},
    "workArea": {"x": 0, "y": 32, "width": 1920, "height": 1048},
    "monitor": 0, "maximized": 0, "fullscreen": False,
}
FOCUS_DESC = (
    "window 0,200 1100x500 focused on the work area 0,32 1920x1048"
)
FOCUS_OLD = (
    "GDBus.Error:org.freedesktop.DBus.Error.UnknownMethod: No such method "
    "\u201cGetFocusedWindowRect\u201d"
)

def doctor_problem(pid, group, severity, probe_ok, repairs, source="probe"):
    title = pid.replace("_", " ").capitalize()
    return {
        "id": pid, "group": group, "severity": severity,
        "source": source, "title": title,
        "detail": "" if probe_ok is not False else f"{title}: demo detail",
        "probe_ok": probe_ok, "repairs": repairs,
    }


def doctor_report(tracker=False, service=False, extension=True):
    """The doctor's --json: `tracker`, `service` and `extension` are the
    probe_ok of tracker_absent, service_other_checkout and
    extension_disabled."""
    return {
        "version": 1,
        "root": "<REPO>",
        "problems": [
            doctor_problem("extension_disabled", "extension", "broken",
                           extension, [{
                               "id": "extension_enable",
                               "kind": "gnome_extension_enable",
                               "label": "Enable the extension",
                               "uuid": "demo-home@example.org",
                               "command": "gnome-extensions enable "
                                          "demo-home@example.org",
                               "sudo": False,
                           }]),
            doctor_problem("tracker_absent", "tracker", "broken", tracker, [
                {
                    "id": "tracker_install",
                    "kind": "dbus_install_extension",
                    "label": "Install the tracker extension",
                    "uuid": TRACKER_UUID,
                    "command": "gdbus call InstallRemoteExtension "
                               + TRACKER_UUID,
                    "sudo": False,
                },
                {
                    "id": "suggested_extensions",
                    "kind": "terminal",
                    "label": "Install the suggested extensions",
                    "command": "sudo -v && echo demo",
                    "sudo": True,
                },
            ]),
            doctor_problem("tracker_api_changed", "tracker", "broken",
                           None, [{
                               "id": "tracker_update", "kind": "manual",
                               "label": "Update the tracker",
                               "command": "", "sudo": False,
                           }], source="deck"),
            doctor_problem("service_other_checkout", "service", "degraded",
                           service, [{
                               "id": "unit_restart",
                               "kind": "systemctl_user",
                               "label": "Restart the deck service",
                               "argv": [["restart", "demo-deck.service"]],
                               "command": "systemctl --user restart "
                                          "demo-deck.service",
                               "sudo": False,
                           }]),
        ],
    }


def install_fake_doctor():
    """The doctor and the interpreter the deck runs it with, in the fake
    checkout; FakeProcesses answers their command line."""
    script = S.FAKE_REPO / "script" / "todo" / "erplibre_home_doctor.py"
    script.write_text("", encoding="utf-8")
    python = S.FAKE_REPO / ".venv.erplibre" / "bin" / "python"
    python.write_text("", encoding="utf-8")
    python.chmod(0o755)


# ----------------------------------------------------------------- worlds


def tracker_status(timers, reason=""):
    """The extension's TrackerStatus answer: the timers when `reason`
    is empty, the failure otherwise."""
    return S.gvariant_string(json.dumps({
        "ok": not reason, "reason": reason, "state": -1 if reason else 1,
        "timers": [] if reason else timers,
    }))


def _actions(h):
    """Every action the deck can run succeeds."""
    answer = h.proc.answer
    for method in (
        "TileWindow", "ToggleTrackerTimer", "ResetAllTrackerTimers",
        "SendKeysToWindow", "FocusWindowById", "MpvSendCommand",
        "FocusClaudeSession", "AcceptClaudeSession",
        "SetClaudeSessionWindow", "KillClaudeSession",
    ):
        answer(f"gdbus {method}", TRUE)
    answer("gdbus AddTrackerTimer", S.gvariant_string("t4"))
    answer("gdbus AddTrackerTimerWithReason", S.gvariant_string(
        json.dumps({"ok": True, "reason": "", "id": "t4"})))
    answer("gdbus HotReload", S.gvariant_string("reloaded"))
    answer("gdbus ApplyLayout", "(2,)\n")
    answer("gdbus RestoreLayout", "(3,)\n")
    answer("gdbus ShowProbeLog", TRUE)
    answer("gdbus ShowAlertHistory", TRUE)
    answer("gdbus GetFocusedWindowId", S.gvariant_string("201"))
    answer("gdbus RenameWorkspace", TRUE)
    answer("gdbus ActivateWorkspace", TRUE)
    answer("gdbus RenameTerminal", TRUE)
    answer("gdbus SetTerminalColor", TRUE)
    for command in (
        "wpctl set-volume", "wpctl set-mute", "wpctl set-default",
        "bluetoothctl power", "bluetoothctl connect",
        "bluetoothctl disconnect", "rfkill block", "rfkill unblock",
    ):
        answer(command)
    # The save dialog answers a name without extension: the export adds
    # ".csv".
    answer("zenity", f"{S.SANDBOX / 'tmp' / 'export' / 'timers'}\n")


def empty_world(h):
    _actions(h)
    answer = h.proc.answer
    answer("gdbus introspect", INTROSPECT_OK)
    answer("gdbus ListTrackerTimers", S.gvariant_string("[]"))
    answer("gdbus TrackerStatus", tracker_status([]))
    answer("gdbus ListWindows", S.gvariant_string("[]"))
    answer("gdbus CaptureLayout", S.gvariant_string("[]"))
    answer("gdbus GetWorkspaces", WORKSPACES_EMPTY)
    answer("gdbus ListTerminals", terminals_answer([]))
    answer("gdbus GetFocusedWindowRect", NO_FOCUS)
    answer("wpctl get-volume", returncode=1)
    answer("wpctl status", returncode=1)
    answer("bluetoothctl show", BT_SHOW.format("no"))
    answer("bluetoothctl devices")
    answer("rfkill list bluetooth")


def noext_world(h):
    empty_world(h)
    h.proc.answer("gdbus introspect", INTROSPECT_NOEXT)


def full_world(h):
    empty_world(h)
    answer = h.proc.answer
    answer("gdbus ListTrackerTimers", S.gvariant_string(json.dumps(TIMERS)))
    answer("gdbus TrackerStatus", tracker_status(TIMERS))
    answer("gdbus ListWindows", S.gvariant_string(json.dumps(WINDOWS)))
    answer("gdbus CaptureLayout", S.gvariant_string(json.dumps(CAPTURED)))
    answer("gdbus GetWorkspaces", WORKSPACES_FULL)
    answer("gdbus ListTerminals", terminals_answer(TERMINALS))
    answer("wpctl get-volume @DEFAULT_AUDIO_SINK@", "Volume: 0.40\n")
    answer("wpctl get-volume @DEFAULT_AUDIO_SOURCE@",
           "Volume: 0.65 [MUTED]\n")
    answer("wpctl status", WPCTL_STATUS)
    answer("bluetoothctl show", BT_SHOW.format("yes"))
    answer("bluetoothctl devices Paired", BT_PAIRED)
    answer("bluetoothctl devices Connected", BT_CONNECTED)
    h.write_json(
        "STATE/erplibre-home/mpv/demo.json",
        {"pid": 1, "title": "Demo stream",
         "url": "https://example.org/demo", "started_at": 1799999000000},
    )
    h.write_json(
        "STATE/erplibre-home/claude/a.json",
        {"session_id": "sess-a", "pid": 0, "cwd": "/srv/demo",
         "description": "Refactor the demo parser module",
         "notification_message": "Allow the edit of parser.py?",
         "ts_active": 100, "ts_stop": 300},
    )
    h.write_json(
        "STATE/erplibre-home/claude/b.json",
        {"session_id": "sess-b", "pid": 0, "cwd": "/srv/demo",
         "description": "Write the demo tests",
         "ts_active": 150, "ts_tool": 200},
    )
    log = S.STATE / "erplibre-home" / "todo" / "todo-demo.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(TODO_LOG, encoding="utf-8")
    h.write_json(
        "STATE/erplibre-home/todo_terminals.json",
        [{"window_id": "101", "name": "TODO 1",
          "opened_at": 1799999000.0, "log_path": str(log)}],
    )
    h.write_json(
        "CONFIG/erplibre-home/layouts.json",
        {"slots": {"1": {"saved_at": "09:30", "count": 1,
                         "windows": SAVED_WINDOWS}}},
    )


def full_fr_world(h):
    full_world(h)
    h.lang = "fr"


def bt_off_world(h):
    full_world(h)
    h.proc.answer("bluetoothctl show", BT_SHOW.format("no"))


def bt_na_world(h):
    """No bluetoothctl; rfkill lists no adapter."""
    full_world(h)
    h.which.discard("bluetoothctl")


def history_world(h):
    empty_world(h)
    S.TRANSLATOR.history = [dict(entry) for entry in HISTORY]


def focus_world(h):
    """EMPTY, with a focused window over part of the work area."""
    empty_world(h)
    h.proc.answer("gdbus GetFocusedWindowRect",
                  S.gvariant_string(json.dumps(FOCUS_RECT)))


def focus_old_world(h):
    """EMPTY, with an extension older than contract 1.8 whose focused
    window is WINDOWS' first, on a primary work area of 1920 x 1048."""
    empty_world(h)
    answer = h.proc.answer
    answer("gdbus GetFocusedWindowRect", returncode=1, stderr=FOCUS_OLD)
    answer("gdbus GetFocusedWindowId", S.gvariant_string("101"))
    answer("gdbus ListWindows", S.gvariant_string(json.dumps(WINDOWS)))
    answer("gdbus GetMonitorGeometry", "(0, 32, 1920, 1048)\n")


def doctor_world(h):
    empty_world(h)
    install_fake_doctor()
    h.proc.answer(f"{DOCTOR_CMD} --json", json.dumps(doctor_report()))
    h.proc.answer("gdbus TrackerStatus", tracker_status([], "tracker_absent"))


def doctor_ext_world(h):
    """DOCTOR, with the extension disabled until EnableExtension."""
    doctor_world(h)
    h.proc.answer(f"{DOCTOR_CMD} --json",
                  json.dumps(doctor_report(extension=False)))
    h.proc.answer("gdbus-shell EnableExtension", TRUE)


def resources_world(h):
    empty_world(h)
    S.install_fake_resources()


def resources_fr_world(h):
    resources_world(h)
    h.lang = "fr"


def old_ext_world(h):
    """EMPTY, with an extension older than contract 1.7."""
    empty_world(h)
    h.proc.answer("gdbus GetWorkspaces", returncode=1,
                  stderr=WORKSPACES_OLD)


def terminals_old_world(h):
    """EMPTY, with an extension older than contract 1.9."""
    empty_world(h)
    h.proc.answer("gdbus ListTerminals", returncode=1,
                  stderr=TERMINALS_OLD)


def _info_sources(h, environ, loadavg):
    """The info plugin's system reads, from invented files and values."""
    info = importlib.import_module("erplibre_streamdeck.plugins.info")
    proc = S.SANDBOX / "tmp" / "proc"
    proc.mkdir(parents=True, exist_ok=True)
    (proc / "uptime").write_text("198000.25 700000.00\n", encoding="utf-8")
    (proc / "loadavg").write_text(loadavg, encoding="utf-8")
    h.patch(info, "PROC_DIR", proc)
    h.patch(info, "ENVIRON", environ)
    h.patch(info, "UNAME", lambda: os.uname_result(
        ("Linux", "demo", "6.1.0-99-demo", "#1", "x86_64")
    ))
    h.patch(info, "CPU_COUNT", lambda: 4)


def info_world(h):
    """EMPTY, and every source of the info page answers."""
    empty_world(h)
    _info_sources(h, {"XDG_SESSION_TYPE": "wayland"},
                  "0.52 0.48 0.40 1/234 5678\n")
    ext = S.SANDBOX / "tmp" / "ext"
    ext.mkdir(parents=True, exist_ok=True)
    (ext / "CONTRACT.md").write_text(
        "# Contract\n\n**Contract version: 1.10**\n", encoding="utf-8"
    )
    h.which |= {"gnome-extensions", "gnome-shell"}
    h.proc.answer(
        "gnome-extensions info erplibre-home@technolibre.ca",
        EXT_INFO.format(path=ext),
    )
    h.proc.answer("gnome-extensions list --details", EXT_LIST)
    h.proc.answer("gnome-shell --version", "GNOME Shell 47.3\n")
    (S.FAKE_REPO / ".erplibre-semver-version").write_text(
        "0.42.0", encoding="utf-8"
    )
    (S.FAKE_REPO / ".odoo-version").write_text("17.0\n", encoding="utf-8")
    git = S.FAKE_DECK / ".git"
    (git / "refs" / "heads").mkdir(parents=True, exist_ok=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git / "refs" / "heads" / "main").write_text(
        "abc1234" + "0" * 33 + "\n", encoding="utf-8"
    )


def info_degraded_world(h):
    noext_world(h)
    _info_sources(h, {"ERPLIBRE_STREAMDECK_HOT_RELOAD": "0"},
                  "9.10 8.00 7.00 9/234 5678\n")
    h.which.add("gnome-extensions")
    h.proc.answer(
        "gnome-extensions info erplibre-home@technolibre.ca",
        "Extension \u201cerplibre-home@technolibre.ca\u201d doesn't "
        "exist\n", returncode=2,
    )
    h.proc.answer("gnome-extensions list --details", ext_list(
        ("broken@demo.invalid", "Demo Broken", True, "ERROR"),
        ("old@demo.invalid", "Demo Old", False, "OUT OF DATE"),
    ))


def info_extensions_world(h):
    info_world(h)
    h.proc.answer("gnome-extensions list --details", EXT_LIST_LONG)


def ext_list_states(clock=True, home=True, home_listed=True):
    """EXT_LIST with Demo Clock and ERPLibre Home enabled and active or
    disabled, ERPLibre Home left out when not `home_listed`; each Path
    under the sandbox, where Demo Clock has a prefs.js
    (info_extension_world)."""
    entries = [
        ("clock@demo.invalid", "Demo Clock", clock,
         "ACTIVE" if clock else "INACTIVE"),
        ("panel@demo.invalid", "Demo Panel", False, "INACTIVE"),
    ]
    if home_listed:
        entries.insert(0, ("erplibre-home@technolibre.ca", "ERPLibre Home",
                           home, "ACTIVE" if home else "INACTIVE"))
    return ext_list(*entries, root=S.SANDBOX / "tmp" / "extensions")


def info_extension_world(h):
    """INFO, each extension's Path in the sandbox, Demo Clock with
    preferences, and every gnome-extensions enable, disable and prefs
    succeeding."""
    info_world(h)
    prefs = S.SANDBOX / "tmp" / "extensions" / "clock@demo.invalid"
    prefs.mkdir(parents=True, exist_ok=True)
    (prefs / "prefs.js").write_text("// invented\n", encoding="utf-8")
    h.proc.answer("gnome-extensions list --details", ext_list_states())
    for verb in ("enable", "disable", "prefs"):
        h.proc.answer(f"gnome-extensions {verb}")


def launch_world(h):
    """EMPTY, and the terminal the TODO key opens is window 201."""
    empty_world(h)
    window = dict(WINDOWS[0], id="201")
    h.proc.answer("gdbus ListWindows", S.gvariant_string(json.dumps(
        [window])))


# ---------------------------------------------------------------- helpers


def tap(h, key):
    """Press `key`, then let any flash it starts expire."""
    h.press(key)
    h.wait(FLASH_GAP)


def tap_job(h, key):
    """Press a key whose action runs as a job: the press shows "…", the
    job runs, one loop pass hands its result back. The clock ends where
    `tap` leaves it, past the flash that result starts: the steps after
    it see the same time (a TODO log name carries the wall clock)."""
    h.press(key)
    h.run_threads()
    h.loop(1)
    h.wait(FLASH_GAP - LOOP_SEC)


def more_until(h, text):
    """The key showing `text` on a paged page, tapping its MORE key
    until one shows it; None when the page has no MORE and no such
    key, or after a whole round."""
    seen = set()
    while face_key(h, text) is None:
        more = next(
            (key for key, face in enumerate(h.deck.rendering())
             if face and face[1].startswith("MORE\n")), None,
        )
        if more is None or h.deck.rendering()[more][1] in seen:
            return None
        seen.add(h.deck.rendering()[more][1])
        tap(h, more)
    return face_key(h, text)


def face_key(h, text):
    """The first key showing `text`, or None when the deck shows none."""
    for key, face in enumerate(h.deck.rendering()):
        if face and face[1] == text:
            return key
    return None


def home_key(h, text):
    """The key showing `text` on the home screen, tapping MORE through
    the home pages until one shows it; None after a whole round. On a
    deck whose home buttons fit, no MORE shows and nothing is pressed."""
    key = face_key(h, text)
    seen = set()
    while key is None:
        more = next(
            (k for k, f in enumerate(h.deck.rendering())
             if f and f[1].startswith("MORE\n")),
            None,
        )
        if more is None or h.deck.rendering()[more][1] in seen:
            return None
        seen.add(h.deck.rendering()[more][1])
        tap(h, more)
        key = face_key(h, text)
    return key


def shown_keys(h):
    """Keys whose face carries a label, in key order."""
    return [k for k, f in enumerate(h.deck.rendering()) if f and f[1]]


def row(h, index, col):
    """Key at `col` of row `index`, or None when the deck lacks it."""
    if index >= h.deck.rows or col >= h.deck.cols:
        return None
    return index * h.deck.cols + col


# ---------------------------------------------------------------- mixin


class Scenarios:
    """Mixed into one TestCase per target."""

    def run_all(self, name, inputs, world, script, pages=()):
        runs = {}
        for cols, rows in S.GEOMETRIES:
            with S.Harness(self.make_target(), cols, rows) as h:
                world(h)
                h.boot()
                missing = [p for p in pages if not h.target.has_page(p)]
                self.assertEqual([], missing, "no plugin for these pages")
                self.assertTrue(h.target.complete(), "plugin missing")
                script(h)
                h.check_clean(self)
                runs[f"{cols}x{rows}"] = h.steps
        S.check_golden(self, name, inputs, runs)

    # -- home screen

    def test_home_empty(self):
        self.run_all("home__empty", EMPTY, empty_world,
                     lambda h: h.loop(1))

    def test_home_full(self):
        def script(h):
            h.loop(1)
            h.wait(2.1)
            h.loop(1)

        self.run_all("home__full", FULL, full_world, script)

    def test_home_full_fr(self):
        self.run_all("home__full_fr", FULL + "; lang fr", full_fr_world,
                     lambda h: h.loop(1))

    def test_home_noext(self):
        def script(h):
            start = h.clock.now

            def on_poll():
                if h.clock.now - start >= 11.0:
                    h.proc.answer("gdbus introspect", INTROSPECT_OK)

            # Rechecks every 5 s: two fail (5.1 s, 10.2 s), the third
            # (15.3 s) finds the extension; none follows by 20.7 s.
            h.loop(70, on_poll=on_poll)

        self.run_all("home__noext", NOEXT, noext_world, script)

    def test_home_presses(self):
        def script(h):
            for label in HOME_LABELS:
                key = home_key(h, label)
                if key is None:
                    continue
                (tap_job if label in HOME_JOBS else tap)(h, key)
                h.goto("idle")
            h.loop(1)  # the mic poll reads the source
            tap(h, face_key(h, "MIC\nOFF"))
            key = home_key(h, "*\n1")
            if key is not None:
                tap_job(h, key)

        self.run_all("home__presses", FULL, full_world, script)

    def test_home_dashboard(self):
        def script(h):
            h.loop(1)
            tiles = [
                k for k, f in enumerate(h.deck.rendering())
                if f and f[0] in DASHBOARD
            ]
            for key in tiles:
                tap(h, key)
                h.goto("idle")

        self.run_all("home__dashboard", FULL, full_world, script)

    def test_flash(self):
        def script(h):
            key = home_key(h, "DEV\nRELOAD")
            h.press(key)
            h.run_threads()
            h.loop(1)  # the result flashes OK
            h.press(key)  # inside the flash: dropped
            h.wait(FLASH_GAP)
            h.loop(2)

        self.run_all("flash", FULL, full_world, script)

    def test_todo_launch(self):
        def script(h):
            key = home_key(h, "TODO")
            if key is None:
                return
            # The terminal starts as a job; its result, back at +0 s,
            # arms the capture.
            tap_job(h, key)
            # Passes at +0.6 s (the flash ends), +0.9 s (the 2 s home
            # refresh), +1.2 s (the capture, due at +1.0 s): the capture
            # never shares a pass with the refresh, whose renders the
            # two implementations count differently.
            h.loop(5)

        self.run_all("todo_launch", EMPTY + "; window 201 opens",
                     launch_world, script)

    # -- pages

    def test_tiling_select(self):
        def script(h):
            h.goto("tiling")
            tap(h, 0)
            tap_job(h, h.deck.key_count() - 1)

        self.run_all("tiling__select", EMPTY, empty_world, script,
                     pages=("tiling",))

    def test_tiling_timeout(self):
        def script(h):
            h.goto("tiling")
            h.press(0)
            h.wait(5.1)
            h.loop(1)

        self.run_all("tiling__timeout", EMPTY, empty_world, script,
                     pages=("tiling",))

    def test_tiling_overlay(self):
        def script(h):
            h.goto("tiling")
            h.loop(1)  # the poll reads the focused window
            tap(h, 0)
            tap_job(h, h.deck.key_count() - 1)

        self.run_all("tiling__overlay", EMPTY + "; " + FOCUS_DESC,
                     focus_world, script, pages=("tiling",))

    def test_tiling_overlay_old(self):
        def script(h):
            h.goto("tiling")
            h.loop(1)

        self.run_all("tiling__overlay_old",
                     EMPTY + "; extension older than 1.8, window 101 "
                     "focused, primary work area 0,32 1920x1048",
                     focus_old_world, script, pages=("tiling",))

    def test_timer_list_actions(self):
        def script(h):
            total = h.deck.key_count()
            h.goto("timer_list")
            h.loop(1)  # the poll reads the timers
            if total - 5 > 1:
                tap_job(h, 1)
            h.loop(7)
            tap_job(h, total - 3)  # NEW
            tap_job(h, total - 4)  # EXPT CSV
            csv_path = S.SANDBOX / "tmp" / "export" / "timers.csv"
            self.assertEqual(
                TIMERS_CSV, csv_path.read_bytes().decode("utf-8")
            )
            tap(h, total - 2)  # RESET ALL
            tap_job(h, total - 1)  # OK
            tap(h, total - 2)  # RESET ALL
            tap(h, 0)  # CANCEL

        self.run_all("timer_list__actions", FULL, full_world, script,
                     pages=("timer_list", "timer_reset_confirm"))

    def test_sound_actions(self):
        def script(h):
            h.goto("sound")
            h.loop(1)  # the page poll reads the levels
            # SINK and SRC open a picker, which reads the devices as a
            # job; on a deck too small for the page, no key does.
            pickers = (1, 2) if h.deck.cols >= 4 and h.deck.rows >= 3 \
                else ()
            for key in shown_keys(h):
                (tap_job if key in pickers else tap)(h, key)
                h.goto("sound")

        self.run_all("sound__actions", FULL, full_world, script,
                     pages=("sound",))

    def test_sound_pickers(self):
        def script(h):
            h.goto("sound_sink")
            h.loop(1)  # the poll reads the devices
            tap_job(h, 2)  # Headset: set-default 52, then the Sound page
            h.goto("sound_source")
            h.loop(1)
            tap(h, 1)  # the default mic: back to the Sound page
            h.goto("sound_source")
            tap(h, 0)  # BACK: the Sound page

        self.run_all("sound__pickers", FULL, full_world, script,
                     pages=("sound", "sound_sink", "sound_source"))

    def test_layout_actions(self):
        def script(h):
            h.goto("layout")
            if h.deck.cols < 4 or h.deck.rows < 3:
                return  # DECK TOO SMALL
            tap(h, 1)  # WKSP: ON to OFF
            tap(h, 2)  # TERM: OFF to ON
            tap_job(h, row(h, 1, 1))  # SAVE 1, with the folders
            h.loop(1)  # LOAD 1 previews the two screens it saved
            tap_job(h, row(h, 2, 1))  # LOAD 1
            tap(h, row(h, 2, 2))  # LOAD 2, an empty slot
            delete = row(h, 3, 1)  # DEL 1
            if delete is None:
                return
            tap(h, delete)
            tap(h, h.deck.key_count() - 1)  # OK

        self.run_all("layout__actions", FULL, full_world, script,
                     pages=("layout", "layout_delete_confirm"))

    def test_a11y_actions(self):
        def script(h):
            h.goto("a11y")
            if h.deck.cols < 4:
                return  # DECK TOO SMALL
            # By position, not by face: at 5x3 the SCALE face covers
            # FONT+, which still answers.
            for col in (2, 2, 1, 3, 4):  # FONT+ x2, FONT-, RESET, LABELS
                key = row(h, 1, col)
                if key is not None:
                    tap(h, key)

        self.run_all("a11y__actions", EMPTY, empty_world, script,
                     pages=("a11y",))

    def _bluetooth(self, name, inputs, world, jobs=True):
        """`jobs`: the toggle and the slots of the two paired devices
        start a job; without an adapter, none does."""

        def script(h):
            cols = h.deck.cols
            h.goto("bluetooth")
            h.loop(1)  # the page poll reads the adapter
            (tap_job if jobs else tap)(h, cols + 1)  # toggle
            for key in range(cols + 2, 2 * cols):  # device slots
                paired = key < cols + 4
                (tap_job if jobs and paired else tap)(h, key)

        self.run_all(name, inputs, world, script, pages=("bluetooth",))

    def test_bluetooth_on(self):
        self._bluetooth("bluetooth__on", FULL, full_world)

    def test_bluetooth_off(self):
        self._bluetooth("bluetooth__off", FULL + "; bluetooth off",
                        bt_off_world)

    def test_bluetooth_na(self):
        self._bluetooth(
            "bluetooth__na",
            FULL + "; no bluetoothctl, rfkill lists no adapter",
            bt_na_world, jobs=False,
        )

    def test_translator_record(self):
        def script(h):
            h.goto("translator")
            record = row(h, 1, 1)
            if h.deck.cols < 4 or record is None:
                return  # DECK TOO SMALL
            tap(h, record)  # REC
            tap(h, record)  # STOP
            h.run_threads()
            h.wait(FLASH_GAP)
            tap(h, row(h, 1, 2))  # STT
            tap(h, row(h, 1, 3))  # OUT
            for col in (5, 4):  # LLM backend, LLM mode
                key = row(h, 1, col)
                if key is not None:
                    tap(h, key)
            tap(h, row(h, 1, 0))  # STR on
            tap(h, row(h, 1, 0))  # STR off

        self.run_all("translator__record", EMPTY, empty_world, script,
                     pages=("translator",))

    def test_translator_vad_timeout(self):
        def script(h):
            h.goto("translator")
            record = row(h, 1, 1)
            if h.deck.cols < 4 or record is None:
                return  # DECK TOO SMALL
            S.TRANSLATOR.vad = True
            tap(h, record)  # REC, voice detection on
            S.TRANSLATOR.on_silence()
            h.loop(1)
            S.TRANSLATOR.vad = False
            tap(h, record)  # REC
            S.TRANSLATOR.timeout = 1
            h.wait(1.1)
            h.loop(1)

        self.run_all("translator__vad_timeout", EMPTY, empty_world,
                     script, pages=("translator",))

    def test_translator_history(self):
        def script(h):
            h.goto("translator_history")
            tap(h, 1)  # the newest entry
            tap(h, h.deck.key_count() - 1)  # CLEAR

        self.run_all("translator_history", EMPTY + "; 2 history entries",
                     history_world, script, pages=("translator_history",))

    def test_claude_session_actions(self):
        def script(h):
            for col in (1, 2, 3, 4):  # FOCUS, ACCEPT, SET WIN, KILL
                key = row(h, 0, col)
                if key is None:
                    continue
                h.goto("claude_session", sid="sess-a")
                tap_job(h, key)

        self.run_all("claude_session__actions", FULL, full_world, script,
                     pages=("claude_session",))

    def test_mpv_session_actions(self):
        def script(h):
            cols = h.deck.cols
            # PLAY/PAUSE, QUIT, VOL -, VOL +
            for key in (1, 2, cols, cols + 1):
                h.goto("mpv_session", pid=1)
                tap_job(h, key)

        self.run_all("mpv_session__actions", FULL, full_world, script,
                     pages=("mpv_session",))

    def test_resources_page(self):
        def script(h):
            total = h.deck.key_count()
            gear, more = total - 1, total - 2
            h.goto("resources")
            h.loop(1)  # the page poll samples
            for _ in range(4):  # MORE, past the last page back to 1
                tap(h, more)
            tap(h, gear)  # the gauge page
            for key in (2, 0, gear, 3, 0):  # RING, BACK, GEAR, LINE, BACK
                tap(h, key)
            tap(h, 0)  # home

        self.run_all("resources__page", RESOURCES, resources_world,
                     script, pages=("resources", "resources_gauge"))

    def test_resources_detail(self):
        def script(h):
            last = h.deck.key_count() - 1
            h.goto("resources")
            h.loop(1)
            tap(h, 1)  # CPU: its processes
            h.loop(1)  # the detail poll: no CPU share yet
            h.wait(2.1)
            h.loop(1)  # the second read: by CPU share
            tap(h, last - 1)  # MORE, or a row, which takes no press
            tap_job(h, last)  # SORT: by memory, read as a job
            tap(h, 0)  # BACK to the gauges

        self.run_all("resources__detail", RESOURCES, resources_world,
                     script, pages=("resources", "resources_detail"))

    def test_resources_page_fr(self):
        def script(h):
            h.goto("resources")
            h.loop(1)

        self.run_all("resources__page_fr", RESOURCES + "; lang fr",
                     resources_fr_world, script, pages=("resources",))

    def test_resources_without_module(self):
        def script(h):
            h.goto("resources")
            h.loop(1)
            tap(h, h.deck.key_count() - 1)  # GEAR
            tap(h, 1)  # BAR, the default, again
            tap(h, 0)  # BACK

        self.run_all("resources__na", EMPTY, empty_world, script,
                     pages=("resources", "resources_gauge"))

    def test_home_resources(self):
        def script(h):
            h.loop(1)  # the home poll's first CPU read
            h.wait(2.1)
            h.loop(1)  # the second: 37 %

        self.run_all("home__resources", RESOURCES, resources_world, script)

    def test_surveillance_page(self):
        def script(h):
            h.loop(1)  # the doctor's poll starts its probe
            h.run_threads()  # --json: 2 problems open
            h.target.kernel.record_failure("timers", "Demo toggle failed")
            h.wait(120)
            h.goto("surveillance")
            tap(h, face_key(h, "TRACKER\n1"))  # the group page
            tap_job(h, 1)  # SHOW: ShowProbeLog
            tap(h, 0)  # BACK to the probes
            tap_job(h, h.deck.key_count() - 1)  # HIST: ShowAlertHistory
            tap_job(h, 1)  # the newest alert: its group's log
            tap(h, 0)  # BACK to the probes
            tap(h, 0)  # home

        self.run_all("surveillance__page", DOCTOR, doctor_world, script,
                     pages=("surveillance", "surveillance_group",
                            "surveillance_history"))

    def test_surveillance_without_doctor(self):
        def script(h):
            h.goto("surveillance")
            tap(h, h.deck.key_count() - 1)  # HIST: nothing yet

        self.run_all("surveillance__empty", EMPTY, empty_world, script,
                     pages=("surveillance", "surveillance_history"))

    def test_surveillance_group_repair(self):
        def script(h):
            h.loop(1)
            h.run_threads()  # --json: the extension disabled
            h.goto("surveillance")
            tap(h, face_key(h, "EXT\n1"))  # the group page
            tap_job(h, 1)  # SHOW: the group's log
            tap(h, face_key(h, "EXT\nOFF"))  # its confirmation
            tap_job(h, 1)  # the problem: its log with the command
            tap(h, 0)  # CANCEL: back to the group page
            tap(h, face_key(h, "EXT\nOFF"))
            # OK ENABLE: EnableExtension, then --json finds it enabled.
            h.proc.answer(f"{DOCTOR_CMD} --json",
                          json.dumps(doctor_report()))
            tap_job(h, face_key(h, "OK\nENABLE"))  # the group: ALL OK
            h.loop(1)
            tap(h, 0)  # BACK to the probes

        self.run_all("surveillance_group__repair", DOCTOR_EXT,
                     doctor_ext_world, script,
                     pages=("surveillance", "surveillance_group",
                            "doctor_confirm"))

    def test_surveillance_group_plain(self):
        def script(h):
            h.target.kernel.record_failure("timers", "Demo toggle failed")
            h.target.kernel.ctx("timers").report(
                "demo_plain", "degraded", "Demo message", group="tools"
            )
            h.goto("surveillance")
            tap(h, more_until(h, "TOOLS\n1"))
            tap_job(h, face_key(h, "DEMO\nPLAIN"))  # no repair: its log
            tap(h, 0)  # BACK
            tap(h, more_until(h, "EXT"))  # never probed: NOT PROBED
            tap(h, 0)
            tap(h, more_until(h, "TIMERS\n1"))
            tap_job(h, face_key(h, "PLUGIN\nTIMERS"))  # its log

        self.run_all("surveillance_group__plain", PLAIN, empty_world,
                     script, pages=("surveillance", "surveillance_group"))

    def test_doctor_repairs(self):
        def script(h):
            h.loop(1)
            h.run_threads()
            h.wait(2.1)
            h.loop(1)  # the home render: no doctor tile
            h.goto("surveillance")
            tap(h, face_key(h, "TRACKER\n1"))
            tap(h, face_key(h, "NO\nTRACKER"))
            # OK TRACKER: GNOME's install, then --json finds it.
            h.proc.answer(f"{DOCTOR_CMD} --json",
                          json.dumps(doctor_report(tracker=True)))
            h.proc.answer("gdbus TrackerStatus", tracker_status([]))
            tap_job(h, face_key(h, "OK\nTRACKER"))  # the group: ALL OK
            # One pass redraws the page once the OK flash expired.
            h.loop(1)
            tap(h, 0)  # BACK to the probes
            tap(h, face_key(h, "SERVICE\n1"))
            tap(h, face_key(h, "OTHER\nCOPY"))
            h.proc.answer(f"{DOCTOR_CMD} --json", json.dumps(
                doctor_report(tracker=True, service=True)))
            tap_job(h, face_key(h, "OK\nRESTART"))  # the group: ALL OK
            h.loop(1)

        def world(h):
            doctor_world(h)
            h.proc.answer("gdbus-shell InstallRemoteExtension",
                          S.gvariant_string("successful"))
            h.proc.answer("systemctl --user restart demo-deck.service")

        self.run_all("doctor__repairs", DOCTOR, world, script,
                     pages=("surveillance_group", "doctor_confirm"))

    def test_info_page(self):
        def script(h):
            h.goto("info")
            h.loop(1)  # the page poll reads every source
            h.target.kernel.record_failure("timers", "Demo toggle failed")
            h.wait(2.1)
            h.loop(1)  # the tick sees the alert book change
            tap(h, 1)  # an item key: nothing happens
            tap(h, more_until(h, "PROBLEMS\n1"))  # the Surveillance page
            tap(h, 0)  # home

        self.run_all("info__page", INFO, info_world, script,
                     pages=("info", "surveillance"))

    def test_info_degraded(self):
        def script(h):
            h.goto("info")  # every item waits for the first read
            h.loop(1)
            more = face_key(h, "MORE\n1/3")
            if more is not None:
                for _ in range(3):  # every screen, then the first again
                    tap(h, more)

        self.run_all("info__degraded", INFO_DEGRADED, info_degraded_world,
                     script, pages=("info",))

    def test_info_extensions(self):
        def script(h):
            h.goto("info")
            h.loop(1)  # the page poll reads every source
            tap(h, more_until(h, "SHELL EXT\n13 ON\n1 ERROR"))
            more = next(
                (key for key, face in enumerate(h.deck.rendering())
                 if face and face[1].startswith("MORE\n")), None,
            )
            h.wait(5.1)
            h.loop(1)  # the poll reads again on this page: no change
            if more is not None:
                for _ in range(5):  # every screen, then the first again
                    tap(h, more)
            tap(h, 0)  # BACK: the Info page
            tap(h, 0)  # home

        self.run_all("info__extensions", INFO_EXTENSIONS,
                     info_extensions_world, script,
                     pages=("info", "info_extensions"))

    def test_info_extension(self):
        def script(h):
            h.goto("info_extensions")
            h.loop(1)  # the page poll reads the list
            tap(h, face_key(h, "Demo\nClock\nON"))  # its page
            # The keys are read first: a flash covers them after a job.
            toggle, prefs = face_key(h, "DISABLE"), face_key(h, "PREFS")
            tap_job(h, prefs)
            h.proc.answer("gnome-extensions list --details",
                          ext_list_states(clock=False))
            tap_job(h, toggle)  # DISABLE, then the list again
            h.loop(1)  # the flash expired: OFF, ENABLE
            h.proc.answer("gnome-extensions list --details",
                          ext_list_states())
            tap_job(h, toggle)  # ENABLE
            h.loop(1)  # ON, DISABLE
            tap(h, 0)  # BACK: the list
            tap(h, 0)  # BACK: the Info page

        self.run_all("info__extension", INFO_EXTENSION,
                     info_extension_world, script,
                     pages=("info", "info_extensions", "info_extension"))

    def test_info_extension_own(self):
        def script(h):
            h.goto("info_extension", uuid="erplibre-home@technolibre.ca")
            h.loop(1)  # the page poll reads the list: no PREFS
            disable = face_key(h, "DISABLE")
            tap(h, disable)  # armed: DISABLE SURE?, nothing runs
            h.wait(5.0)
            h.loop(1)  # the delay ran out: DISABLE again
            tap(h, disable)  # armed
            h.proc.answer("gnome-extensions list --details",
                          ext_list_states(home=False))
            tap_job(h, disable)  # confirmed: disable, the list again
            h.loop(1)  # the flash expired: OFF, ENABLE
            h.proc.answer("gnome-extensions list --details",
                          ext_list_states(home_listed=False))
            h.wait(5.0)
            h.loop(1)  # the poll misses it: the tick leaves for the list

        self.run_all("info__extension_own",
                     INFO_EXTENSION + "; ERPLibre Home is then uninstalled",
                     info_extension_world, script,
                     pages=("info_extensions", "info_extension"))

    def test_workspaces_page(self):
        def script(h):
            total = h.deck.key_count()
            h.goto("workspaces")
            h.loop(1)  # the page poll reads the workspaces
            more = face_key(h, "MORE\n1/2")
            if more is not None:
                tap(h, more)  # the second screen
                tap(h, more)  # back to the first
            tap_job(h, 2)  # the first workspace: ActivateWorkspace 0
            tap_job(h, 1)  # RENAME: RenameWorkspace -1
            tap(h, total - 1)
            tap(h, 0)  # home
            h.loop(1)  # the home poll reads them again

        self.run_all("workspaces__page", FULL, full_world, script,
                     pages=("workspaces",))

    def test_workspaces_old_extension(self):
        def script(h):
            h.loop(1)  # the home poll: no such method
            h.goto("workspaces")
            tap(h, 1)  # RENAME: nothing to rename
            h.loop(1)

        self.run_all("workspaces__old", EMPTY + "; extension older than 1.7",
                     old_ext_world, script, pages=("workspaces",))

    def test_terminals_page(self):
        def script(h):
            h.goto("terminals")
            h.loop(1)  # the page poll reads the terminals
            more = face_key(h, "MORE\n1/2") or face_key(h, "MORE\n1/3")
            if more is not None:
                tap(h, more)  # the next screen
                h.goto("idle")
                h.goto("terminals")
            tap_job(h, 1)  # the first terminal: FocusWindowById 12
            tap(h, 0)  # home
            h.loop(1)  # the home poll reads them again

        self.run_all("terminals__page", FULL, full_world, script,
                     pages=("terminals",))

    def test_terminals_holding(self):
        def script(h):
            h.goto("terminals")
            h.loop(1)
            h.press_down(1)  # frame 0 of the ring
            h.wait(1.5)
            h.loop(1)  # half the ring
            h.wait(1.2)
            h.loop(1)  # 3 s held: the menu of terminal 12
            h.release(1)  # reaches no one
            tap(h, 0)  # BACK to the list
            h.press_down(2)
            h.wait(1.0)
            h.loop(1)
            h.release(2)  # a short press: FocusWindowById 31
            h.run_threads()
            h.loop(1)
            h.press_down(1)
            h.press(0)  # another key cancels the hold: home

        self.run_all("terminals__holding", FULL + "; holds of 3 s and 1 s",
                     full_world, script, pages=("terminals",
                                                "terminal_menu"))

    def test_terminals_shifted_during_a_press(self):
        def script(h):
            h.goto("terminals")
            h.loop(1)
            h.press_down(1)  # terminal 12 under the finger
            # Window 5 opens on the first workspace: the poll puts it on
            # key 1, and the release still focuses window 12.
            h.proc.answer("gdbus ListTerminals", terminals_answer(
                [terminal("5", "new")] + TERMINALS))
            h.wait(1.0)
            h.loop(1)
            h.release(1)  # FocusWindowById 12
            h.run_threads()
            h.loop(1)
            h.press_down(1)  # terminal 5 under the finger
            h.proc.answer("gdbus ListTerminals", terminals_answer(TERMINALS))
            h.wait(1.0)
            h.loop(1)  # window 5 closes; key 1 shows terminal 12 again
            h.wait(2.1)
            h.loop(1)  # 3 s held: window 5 is gone, ERR and no menu

        self.run_all("terminals__shifted",
                     FULL + "; a window opens, then closes, under a press",
                     full_world, script, pages=("terminals",
                                                "terminal_menu"))

    def test_terminals_old_extension(self):
        def script(h):
            h.loop(1)  # the home poll: no such method
            h.goto("terminals")
            h.press_down(1)  # no hold without terminals
            h.release(1)
            h.loop(1)

        self.run_all("terminals__old",
                     EMPTY + "; extension older than 1.9",
                     terminals_old_world, script, pages=("terminals",))

    def test_terminal_menu_palette(self):
        def script(h):
            h.goto("terminal_menu", menu_id="12")
            h.loop(1)  # the page poll reads the terminals
            if h.deck.key_count() < 5:
                return
            # The keys are read first: a flash covers them after a job.
            rename = face_key(h, "RENAME")
            none = face_key(h, "NO\nCOLOR")
            more = next((k for k, f in enumerate(h.deck.rendering())
                         if f and f[1].startswith("MORE\n")), None)
            tap_job(h, rename)
            tap_job(h, none + 1)  # the first colour of the palette
            if more is not None:
                tap(h, more)
                h.loop(1)
            tap_job(h, none)  # NO COLOR
            tap(h, 0)  # BACK to the list

        self.run_all("terminal_menu__palette", FULL, full_world, script,
                     pages=("terminal_menu", "terminals"))

    def test_terminal_menu_gone(self):
        def script(h):
            h.goto("terminal_menu", menu_id="20")
            h.loop(1)
            h.proc.answer("gdbus ListTerminals", terminals_answer(
                [t for t in TERMINALS if t["id"] != "20"]))
            h.wait(1.0)
            h.loop(2)  # the poll misses it, the tick leaves for the list

        self.run_all("terminal_menu__gone", FULL + "; window 20 closes",
                     full_world, script,
                     pages=("terminal_menu", "terminals"))

    def test_todo_session_menu(self):
        def script(h):
            h.goto("todo_session", window_id="101")
            if h.deck.cols < 4:
                return  # DECK TOO SMALL
            tap_job(h, h.deck.cols)  # [1] First
            tap_job(h, 1)  # ENTER
            tap_job(h, 2)  # FOCUS
            h.loop(4)
            tap(h, 3)  # FORGET

        self.run_all("todo_session__menu", FULL, full_world, script,
                     pages=("todo_session",))

    def test_todo_session_closed(self):
        def script(h):
            h.goto("todo_session", window_id="101")
            h.proc.answer("gdbus ListWindows", S.gvariant_string(
                json.dumps(WINDOWS[1:])))
            # The page tick sees the window gone and goes home. The home
            # refresh is pinned on its own, once due on every schedule:
            # the passes right after the return are not.
            h.loop(1)
            h.wait(2.1)
            h.loop(1)

        self.run_all("todo_session__closed", FULL + "; window 101 closes",
                     full_world, script, pages=("todo_session",))


class PackagePages(Scenarios, unittest.TestCase):
    make_target = staticmethod(S.PackageTarget)


class PackageDashboardTap(unittest.TestCase):
    """A dashboard tap opens what the key showed at the last render,
    where the single file recomputed the tile from a fresh read: the
    one change of behaviour of the package, so no golden pins it."""

    def test_tap_opens_the_session_the_key_showed(self):
        with S.Harness(S.PackageTarget(), 5, 3) as h:
            full_world(h)
            h.boot()
            tiles = [
                k for k, f in enumerate(h.deck.rendering())
                if f and f[0] in DASHBOARD
            ]
            key = face_key(h, "Demo\nstream")
            self.assertEqual(tiles[0], key)
            # A newer player appears after the render: a fresh read
            # lists it first, the key still shows pid 1.
            h.write_json(
                "STATE/erplibre-home/mpv/later.json",
                {"pid": os.getpid(), "title": "Later stream",
                 "url": "https://example.org/later",
                 "started_at": 1799999900000},
            )
            mpv = sys.modules["erplibre_streamdeck.plugins.mpv_sessions"]
            self.assertEqual(os.getpid(), mpv.load_sessions()[0]["pid"])
            h.press(key)
            h.check_clean(self)
            self.assertEqual("mpv_session", h.target.page())
            self.assertEqual(1, h.target.kernel.state("mpv_sessions").pid)


class GoldenWriterTest(unittest.TestCase):
    RUNS = {"3x2": [{"do": "boot", "page": "idle", "screen": ["é"]}]}

    def test_update_writes_then_compare_reads(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            S, "GOLDEN_DIR", Path(tmp)
        ):
            env = {S.GOLDEN_ENV: S.GOLDEN_UPDATE}
            with mock.patch.dict(os.environ, env):
                S.check_golden(self, "w", {"k": 1}, self.RUNS)
            text = S.golden_path("w").read_text(encoding="utf-8")
            self.assertEqual(
                S.golden_dumps(
                    {"format": 1, "inputs": {"k": 1},
                     "geometries": self.RUNS}
                ),
                text,
            )
            with mock.patch.dict(os.environ, {S.GOLDEN_ENV: ""}):
                S.check_golden(self, "w", {"k": 1}, self.RUNS)

    def test_dumps_puts_one_key_snapshot_per_line(self):
        ops = [["text", [20, 19], "N/A", {"fill": [255, 255, 255]}]] * 3
        step = {
            "do": "boot",
            "effects": ["gdbus introspect"],
            "files": {},
            "page": "idle",
            "screen": [["3c3c3c", "BACK", None], ["14141e", "", None, ops]],
        }
        body = {"format": 1, "geometries": {"3x2": [step]}, "inputs": "é"}
        text = S.golden_dumps(body)
        self.assertEqual(
            "{\n"
            ' "format": 1,\n'
            ' "geometries": {\n'
            '  "3x2": [\n'
            "   {\n"
            '    "do": "boot",\n'
            '    "effects": ["gdbus introspect"],\n'
            '    "files": {},\n'
            '    "page": "idle",\n'
            '    "screen": [\n'
            '     ["3c3c3c", "BACK", null],\n'
            "     " + json.dumps(["14141e", "", None, ops]) + "\n"
            "    ]\n"
            "   }\n"
            "  ]\n"
            " },\n"
            ' "inputs": "é"\n'
            "}\n",
            text,
        )
        self.assertEqual(body, json.loads(text))


if __name__ == "__main__":
    unittest.main()
