#!/usr/bin/env python3
# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""ERPLibre Stream Deck — the deck program of ERPLibre Home.

Run as a directory: python erplibre_streamdeck, from the root of this
repository. Inside ERPLibre it is the erplibre-home-streamdeck user
service (DECK_PROGRAM=tiler) and `make streamdeck_erplibre`.
--list-plugins prints what the loader finds, --catalog what a
keymap.json layout may name, as JSON (see keymap.catalog), and
--preflight imports what a start imports (preflight()); none opens the
deck nor takes its lock. -h and --help
print the usage and exit 0; any other argument prints it on stderr and
exits 2. Neither takes the lock nor imports app, which imports the Stream
Deck library.

Python puts this directory first on sys.path; it is replaced by its
parent, the repository root, where the package, deck_lock and
translator live."""

import argparse
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:] = [
    p for p in sys.path if os.path.abspath(p or os.curdir) != _HERE
]
sys.path.insert(0, os.path.dirname(_HERE))

import deck_lock  # noqa: E402

EPILOG = """\
Settings: $XDG_CONFIG_HOME/erplibre-home/streamdeck.conf (default
~/.config/erplibre-home/streamdeck.conf), read through ERPLibre's
script/install/erplibre_home_settings.sh: DECK_PLUGINS_OFF,
DECK_SESSION_REFRESH_SEC. The ERPLibre checkout is $ERPLIBRE_ROOT, or
three levels up from a clone at script/stream_deck/deck/; without one,
the defaults.

Home keys: ~/.config/erplibre-home/keymap.json, written by the GNOME
extension: the home layout of each deck model, read at start. Without
it, or for a model it does not name, the automatic layout.

Exit codes:
  0    the program ended, or --help / --list-plugins / --catalog /
       --preflight
  1    an unexpected error, its traceback on stderr
  %(busy)d    another program holds the deck lock, or a bad option
  %(no_deck)d    no Stream Deck with a screen is plugged in
  143  stopped by SIGTERM, after the deck is reset
The service does not restart on %(busy)d or %(no_deck)d.

Hot reload: when a .py file of the program changes, or on SIGHUP
(systemctl --user reload erplibre-home-streamdeck.service), the deck is
reset and the process replaced by its new code, same PID, once the new
code compiles and imports. ERPLIBRE_STREAMDECK_HOT_RELOAD=0 turns the
file watcher off; SIGHUP still reloads.
""" % {
    "busy": deck_lock.BUSY_EXIT,
    "no_deck": deck_lock.NO_DECK_EXIT,
}


def parser():
    """The command line; argparse exits 0 on -h and 2 on any other
    argument it does not know, before main() or list_plugins() runs."""
    p = argparse.ArgumentParser(
        prog="python erplibre_streamdeck",
        description=(
            "ERPLibre Stream Deck, the deck program of ERPLibre Home.\n"
            "Without an option, it takes the deck lock and runs the deck."
        ),
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    only = p.add_mutually_exclusive_group()
    only.add_argument(
        "--list-plugins",
        action="store_true",
        help=(
            "print what the plugin loader finds, without opening the"
            " deck or taking its lock"
        ),
    )
    only.add_argument(
        "--catalog",
        action="store_true",
        help=(
            "print as JSON the actions, icons and deck models a"
            " keymap.json layout may name, without opening the deck or"
            " taking its lock"
        ),
    )
    only.add_argument(
        "--preflight",
        action="store_true",
        help=(
            "import every module and plugin a start imports, without"
            " opening the deck or taking its lock; exit 0 when all import"
            " (hot reload runs it before replacing the program)"
        ),
    )
    return p


# The lock is the first statement (tests/test_deck_lock.py checks it);
# then the deck runs with hot reload: a source change or a SIGHUP
# replaces the process with its new code (hot_reload). The SIGHUP
# handler is installed before app is imported, which takes the longest.
# A process started by a reload whose start fails, app's import
# included, waits for a fixed source instead of exiting
# (Reloader.wait_for_fix); any other failure exits 1 as before.
# Each start, a reload's included, records the version it loaded
# (running.record) for the extension, once app's import succeeds: a
# reload whose import fails leaves the previous record as it was while
# it waits for a fix. A stop removes the record, an exec leaves it to
# the next start, which rewrites it.
def main():
    deck_lock.acquire_or_exit("tiler")
    deck_lock.exit_on_sigterm()
    from erplibre_streamdeck import hot_reload, running

    reloader = hot_reload.Reloader.from_environ()
    reloader.install_sighup()
    try:
        from erplibre_streamdeck import app

        try:
            running.record()
        except OSError as exc:
            print(f"[erplibre-home] running version not recorded: {exc}",
                  file=sys.stderr, flush=True)
        app.main(reloader)
    except Exception:
        if not reloader.reloaded or reloader.running:
            raise
        import traceback

        reloader.wait_for_fix(traceback.format_exc())
    finally:
        running.forget()


def preflight():
    """Import what a start imports, without the lock or a deck: every
    module of the package except plugins/ and this one, then the
    plugins as the loader loads them (an off plugin stays unimported).
    Exit 0 when all import; an error propagates (exit 1, traceback on
    stderr). A plugin that fails to import is refused by the loader, as
    at a start, and does not fail the preflight: the deck runs without
    it. hot_reload runs it before a reload."""
    import importlib

    package = _HERE
    for dirpath, dirnames, filenames in os.walk(package):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in ("__pycache__", "plugins") and not d.startswith(".")
        )
        rel = os.path.relpath(dirpath, os.path.dirname(package))
        prefix = rel.replace(os.sep, ".")
        for name in sorted(filenames):
            if not name.endswith(".py") or name.startswith("."):
                continue
            stem = name[:-3]
            if dirpath == package and stem == "__main__":
                continue
            module = prefix if stem == "__init__" else f"{prefix}.{stem}"
            importlib.import_module(module)
    from erplibre_streamdeck import app, loader

    loader.load(off=app.read_deck_settings()["plugins_off"])
    return 0


def list_plugins():
    from erplibre_streamdeck import app, loader

    _, report = loader.load(off=app.read_deck_settings()["plugins_off"])
    for line in report.lines():
        print(line)
    return 0


def catalog():
    """Every plugin present that may have a home button, off ones
    included: a layout may name a plugin this workstation turns off, and
    the deck leaves its key empty. An off plugin is not imported, as
    DECK_PLUGINS_OFF promises: its id comes from its file name, and it
    is left out when its file shows it has no home button
    (loader.may_have_home_button). A plugin printing at import goes to
    stderr, not into the JSON."""
    import contextlib
    import json

    from erplibre_streamdeck import keymap, loader

    with contextlib.redirect_stdout(sys.stderr):
        from erplibre_streamdeck import app

        plugins, report = loader.load(
            off=app.read_deck_settings()["plugins_off"]
        )
        off = [
            pid
            for pid, path in report.off_files.items()
            if loader.may_have_home_button(path)
        ]
        data = keymap.catalog(plugins, off)
    print(json.dumps(data, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    args = parser().parse_args()
    if args.list_plugins:
        sys.exit(list_plugins())
    if args.catalog:
        sys.exit(catalog())
    if args.preflight:
        sys.exit(preflight())
    main()
