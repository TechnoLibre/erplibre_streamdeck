# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Hot reload: the deck program replaces itself with its new code.

A running process keeps the code it imported at start. SourceWatcher
notices that a source file changed; Reloader also takes a SIGHUP
(`systemctl --user reload`, the unit's ExecReload). app.main() asks
Reloader.due() from its main loop, shuts the plugins down and resets the
deck as on any stop, then calls Reloader.reexec(): os.execv of the same
interpreter and arguments. The PID stays, so systemd sees neither a stop
nor a start, and the new process takes the deck lock again (the lock's
descriptor is close-on-exec, see deck_lock).

What is watched, as (mtime_ns, size), every POLL_SEC:
- every .py file under the package, plugins and ui included, recursively;
  a file added there counts, since the loader discovers plugins by file;
- the .py files of the user plugin directory (paths.user_plugin_dir());
- the modules of the repository root the process has imported
  (deck_lock, the translator), adopted as they appear in sys.modules;
- the modules it has imported from the ERPLibre checkout's script/
  directory (the Resources plugin's script/todo/system_resources.py),
  adopted the same way;
- the files a plugin expected and could not load (expect()): missing,
  or present and refused, as they were then. Their appearance or change
  is a change, so a module that returns with a branch is loaded again.
__pycache__, names starting with "." (editor locks, swap files) and any
other suffix are ignored. Data files are not watched: settings.json and
layouts.json are written by the deck itself, so watching them would
reload on each of its own writes, and the extension restarts the
service after it writes keymap.json.

A change is reloaded once it has settled: two polls at least
SETTLE_SEC apart see the same files, same mtimes and sizes. The mtimes
themselves are not trusted: a copy that keeps them (cp -p, rsync -a,
tar) writes old mtimes in the middle of an update. An editor that writes
in several steps is waited for, and a file that keeps changing never
reloads. The changed files are then compiled in memory (no .pyc
written), and the program is imported in a child process with
--preflight (PREFLIGHT_ARGS): every module of the package, the plugins
the loader loads, no lock taken and no deck opened. A failure keeps the
old code running and is journaled once for that state of the files; the
next change is checked again. A SIGHUP checks every watched file the
same way, since it does not say what changed.

The checks cannot run the start itself. A new process that a reload
started and that fails before its deck runs (Reloader.reloaded, carried
across the exec by RELOADED_ENV) does not exit: __main__ calls
wait_for_fix(), which keeps the lock and the PID, journals the error and
reloads on the next change or SIGHUP. Exiting would leave systemd to
restart the same broken code until its start limit marks the unit
failed, with no process left to see the fix.

SIGHUP is ignored across the exec (an ignored disposition survives it)
until the new process installs its handler: its default action would
end the process, and systemd does not restart a unit that a SIGHUP
ended.

ENV_VAR set to 0, off, false or no turns the watcher off; SIGHUP still
reloads. Only __main__ builds a Reloader: app.main() without one, as the
tests call it, never reloads."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from erplibre_streamdeck import paths

ENV_VAR = "ERPLIBRE_STREAMDECK_HOT_RELOAD"
OFF_VALUES = ("0", "off", "false", "no")
# How often the files are looked at, and how old the newest change must
# be before it is reloaded.
POLL_SEC = 2.0
SETTLE_SEC = 1.0
# The child process that imports the new code before the exec, and how
# long it may take.
PREFLIGHT_ARGS = ("--preflight",)
PREFLIGHT_TIMEOUT_SEC = 60.0
PACKAGE_DIR = Path(__file__).resolve().parent
# Set in the environment of the exec, read and removed by from_environ():
# this process was started by a reload.
RELOADED_ENV = "ERPLIBRE_STREAMDECK_RELOADED"
# How often wait_for_fix() asks due().
FIX_POLL_SEC = 0.5
# expect()'s files: {absolute path: (mtime_ns, size) or None if missing}.
_EXPECTED = {}


def _journal(msg):
    print(f"[erplibre-home] {msg}", file=sys.stderr, flush=True)


def watcher_enabled(environ=None):
    """False when ENV_VAR is one of OFF_VALUES, in any case; True when
    unset or anything else."""
    environ = os.environ if environ is None else environ
    return environ.get(ENV_VAR, "").strip().lower() not in OFF_VALUES


def expect(path):
    """Watch `path`, a module a plugin could not load, from its state
    now: its appearance, removal or change is a change. A file never
    imported is not watched otherwise, so without this a module missing
    at the start, or refused, stays unloaded after it is fixed."""
    path = os.path.abspath(str(path))
    _EXPECTED[path] = SourceWatcher._stat(path)


def _watched(name):
    return name.endswith(".py") and not name.startswith(".")


def compile_errors(files):
    """[(path, message)] of the files of `files` that do not compile.
    Each is compiled in memory: nothing is written. A file that has
    vanished is skipped: its removal is the change."""
    errors = []
    for path in files:
        try:
            source = Path(path).read_bytes()
        except FileNotFoundError:
            continue
        except OSError as exc:
            errors.append((path, f"{type(exc).__name__}: {exc}"))
            continue
        try:
            compile(source, str(path), "exec", dont_inherit=True)
        except (SyntaxError, ValueError) as exc:
            if isinstance(exc, SyntaxError) and exc.lineno:
                errors.append((path, f"line {exc.lineno}: {exc.msg}"))
            else:
                errors.append((path, f"{type(exc).__name__}: {exc}"))
    return errors


class SourceWatcher:
    """The watched files at start (the baseline) against the files now.

    `package_dir`, `user_dir` and `root_dir` are the first three sources
    listed in the module docstring, `extra_dirs` the directories whose
    imported modules are watched too (the checkout's script/ by default);
    `modules` returns the loaded modules (sys.modules by default);
    `expected` returns expect()'s {path: state} (_EXPECTED by default);
    `clock` times the settling. poll() is called from one thread only."""

    def __init__(self, package_dir=PACKAGE_DIR, user_dir=None,
                 root_dir=None, modules=None, clock=time.monotonic,
                 settle_sec=SETTLE_SEC, extra_dirs=None, expected=None):
        self.package_dir = Path(package_dir)
        self.user_dir = (
            paths.user_plugin_dir() if user_dir is None else Path(user_dir)
        )
        self.root_dir = (
            self.package_dir.parent if root_dir is None else Path(root_dir)
        )
        if extra_dirs is None:
            extra_dirs = (
                [] if paths.REPO_ROOT is None
                else [paths.REPO_ROOT / "script"]
            )
        self.extra_dirs = [Path(d) for d in extra_dirs]
        self._modules = (lambda: sys.modules) if modules is None else modules
        self._expected = (
            (lambda: _EXPECTED) if expected is None else expected
        )
        self._clock = clock
        self.settle_sec = settle_sec
        self.baseline = self.snapshot()
        # The snapshot whose check failed: not checked again.
        self._refused = None
        # (snapshot, clock) of the first poll that saw the current
        # changes as they are now; None without a change.
        self._pending = None

    def _discovered(self):
        """The .py files of the package tree and of the user plugin
        directory: a file that appears there is a change."""
        found = []
        for dirpath, dirnames, filenames in os.walk(self.package_dir):
            dirnames[:] = [
                d for d in dirnames
                if d != "__pycache__" and not d.startswith(".")
            ]
            found += [
                os.path.join(dirpath, f) for f in filenames if _watched(f)
            ]
        try:
            found += [
                str(self.user_dir / f)
                for f in os.listdir(self.user_dir)
                if _watched(f)
            ]
        except OSError:
            pass
        return found

    def _imported(self):
        """The .py files of the loaded modules directly under root_dir,
        or anywhere under one of extra_dirs."""
        found = []
        for module in list(self._modules().values()):
            path = getattr(module, "__file__", None)
            if not path or not path.endswith(".py"):
                continue
            path = os.path.abspath(path)
            parents = Path(path).parents
            if parents[0] == self.root_dir or any(
                d in parents for d in self.extra_dirs
            ):
                found.append(path)
        return found

    @staticmethod
    def _stat(path):
        try:
            st = os.stat(path)
        except OSError:
            return None
        return (st.st_mtime_ns, st.st_size)

    def snapshot(self):
        """{path: (mtime_ns, size)} of every watched file now."""
        snap = {}
        for path in (
            self._discovered() + self._imported() + list(self._expected())
        ):
            stat = self._stat(path)
            if stat is not None:
                snap[path] = stat
        return snap

    def name(self, path):
        """`path` relative to root_dir, to the user plugin directory's
        parent, or to the parent of the extra directory holding it; the
        path itself otherwise."""
        bases = [self.root_dir, self.user_dir.parent]
        bases += [d.parent for d in self.extra_dirs]
        for base in bases:
            try:
                return str(Path(path).relative_to(base))
            except ValueError:
                continue
        return str(path)

    def changes(self, snap):
        """The paths that differ between the baseline and `snap`, sorted:
        changed, added or removed. A module file imported since the
        baseline (a lazy import) joins the baseline instead; an expected
        file joins it as expect() saw it, None when missing, so that its
        appearance differs."""
        for path, state in dict(self._expected()).items():
            self.baseline.setdefault(path, state)
        discovered = set(self._discovered())
        for path, stat in snap.items():
            if path not in self.baseline and path not in discovered:
                self.baseline[path] = stat
        keys = set(self.baseline) | set(snap)
        return sorted(
            p for p in keys if self.baseline.get(p) != snap.get(p)
        )

    def settled(self, snap):
        """True when an earlier poll, settle_sec ago or more, saw the
        same `snap`; a different one starts the wait again."""
        now = self._clock()
        if self._pending is None or self._pending[0] != snap:
            self._pending = (snap, now)
            return False
        return now - self._pending[1] >= self.settle_sec

    def poll(self, check):
        """The names of the changed files when they are settled and
        `check(paths)` accepts them (returns a falsy value), else None.
        `check` returns a message to journal when it refuses; the
        message is journaled once for that state of the files."""
        snap = self.snapshot()
        changed = self.changes(snap)
        if not changed:
            self._pending = None
            return None
        if not self.settled(snap):
            return None
        if snap == self._refused:
            return None
        problem = check([p for p in changed if p in snap])
        if problem:
            self._refused = snap
            _journal(f"hot reload refused, old code kept: {problem}")
            return None
        return [self.name(p) for p in changed]


def default_command():
    """(interpreter, program): the interpreter with its own options, as
    sys.orig_argv gives them, and sys.argv, the program path and its
    arguments. Without orig_argv, or when its tail is not sys.argv, the
    interpreter alone."""
    orig = list(getattr(sys, "orig_argv", None) or [])
    program = list(sys.argv)
    opts = []
    if program and len(orig) > len(program) and (
        orig[len(orig) - len(program):] == program
    ):
        opts = orig[1:len(orig) - len(program)]
    return [sys.executable] + opts, program


class Reloader:
    """When to reload and how. `watcher` is a SourceWatcher or None
    (ENV_VAR off); `execv` and `preflight` are injected by the tests.
    `command` is (interpreter, program) as default_command() gives it:
    the exec runs interpreter + program, the preflight interpreter +
    the program path + PREFLIGHT_ARGS."""

    def __init__(self, watcher=None, *, execv=os.execv, preflight=None,
                 command=None, clock=time.monotonic, poll_sec=POLL_SEC,
                 reloaded=False, sleep=time.sleep):
        self.watcher = watcher
        # Started by a reload: a failed start waits for a fix
        # (wait_for_fix) instead of exiting.
        self.reloaded = reloaded
        # Set by app.main() once its first deck runs: a failure from then
        # on is not a failed start.
        self.running = False
        self._sleep = sleep
        self._execv = execv
        self._preflight = self.run_preflight if preflight is None else (
            preflight
        )
        self.interpreter, self.program = (
            default_command() if command is None else command
        )
        self._clock = clock
        self.poll_sec = poll_sec
        self._next_poll = clock()
        self.hup = False
        # The snapshot a SIGHUP check refused: a second SIGHUP on the
        # same files is not checked again, only journaled.
        self._hup_refused = None

    @classmethod
    def from_environ(cls, environ=None, **kwargs):
        """A Reloader with a watcher unless ENV_VAR turns it off; one
        journal line when it is off. RELOADED_ENV is removed from
        `environ` (os.environ by default), so the programs the deck
        starts do not inherit it, and sets `reloaded`."""
        target = os.environ if environ is None else environ
        kwargs.setdefault(
            "reloaded", target.pop(RELOADED_ENV, None) is not None
        )
        watcher = None
        if watcher_enabled(environ):
            watcher = SourceWatcher()
        else:
            _journal(f"hot reload: watcher off ({ENV_VAR}), SIGHUP only")
        return cls(watcher, **kwargs)

    def install_sighup(self):
        """SIGHUP asks for a reload: the handler only sets a flag, which
        due() reads in the main thread."""

        def asked(_signum, _frame):
            self.hup = True

        signal.signal(signal.SIGHUP, asked)

    def check(self, files, watcher=None):
        """None when every file of `files` compiles and the preflight
        passes; the reason otherwise, the files named by `watcher`
        (self.watcher by default)."""
        errors = compile_errors(files)
        if errors:
            watcher = watcher or self.watcher
            name = watcher.name if watcher else str
            return "; ".join(f"{name(p)}: {msg}" for p, msg in errors)
        return self._preflight()

    def run_preflight(self):
        """Import the program in a child process with PREFLIGHT_ARGS:
        None on exit 0, the exit code and the last line of stderr
        otherwise."""
        try:
            done = subprocess.run(
                self.interpreter + self.program[:1] + list(PREFLIGHT_ARGS),
                capture_output=True, text=True,
                timeout=PREFLIGHT_TIMEOUT_SEC,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return f"preflight: {exc}"
        if done.returncode == 0:
            return None
        tail = (done.stderr.strip().splitlines() or [""])[-1]
        return f"preflight exit {done.returncode}: {tail}"

    def due(self):
        """A one-line reason to reload now, or None. A SIGHUP is answered
        at once; the files are looked at every poll_sec."""
        if self.hup:
            self.hup = False
            return self._hup_reason()
        if self.watcher is None:
            return None
        now = self._clock()
        if now < self._next_poll:
            return None
        self._next_poll = now + self.poll_sec
        changed = self.watcher.poll(self.check)
        if changed is None:
            return None
        return "source changed: " + ", ".join(changed)

    def _hup_reason(self):
        watcher = self.watcher or SourceWatcher()
        snap = watcher.snapshot()
        if snap == self._hup_refused:
            _journal("SIGHUP: same files as the refused reload, old code kept")
            return None
        problem = self.check(sorted(snap), watcher)
        if problem:
            self._hup_refused = snap
            _journal(f"SIGHUP: hot reload refused, old code kept: {problem}")
            return None
        return "SIGHUP"

    def wait_for_fix(self, error):
        """The start of a reloaded process failed with `error` (a
        traceback): journal it, then ask due() every FIX_POLL_SEC and
        reexec() on the first reason. Returns only when reexec is a test
        double. Without a watcher only a SIGHUP ends the wait."""
        for line in error.rstrip().splitlines():
            _journal(line)
        _journal(
            "start after a hot reload failed: deck dark, waiting for a"
            " fixed source or a SIGHUP"
        )
        while True:
            self._sleep(FIX_POLL_SEC)
            reason = self.due()
            if reason:
                self.reexec(reason)
                return

    def reexec(self, reason):
        """Journal `reason`, then replace the process with interpreter +
        program, RELOADED_ENV set and SIGHUP ignored until the new
        process installs its handler. Called once the deck is reset and
        closed."""
        _journal(f"{reason}, reloading")
        sys.stdout.flush()
        sys.stderr.flush()
        os.environ[RELOADED_ENV] = "1"
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        argv = self.interpreter + self.program
        self._execv(argv[0], argv)
