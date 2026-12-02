# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The one client of the ERPLibre Home extension's D-Bus interface.

call() runs `gdbus call` and returns a Reply; it never raises: a
missing gdbus, a timeout or undecodable output give returncode None.
A str argument reaches gdbus as a GVariant string literal
(string_literal), any other value as its str(): an int for an "i"
argument. gdbus reads an argument as GVariant text first; a bare text
it cannot read it then quotes without escaping its backslashes, which
mangles a JSON text and refuses one holding an escaped double quote.
`timeout` is both gdbus's own (--timeout: without it, D-Bus's 25 s
default ends a call that waits on the user) and, a few seconds longer,
the subprocess's. When an argument starts with "-" (a negative "i"),
"--" precedes the arguments: gdbus would read it as an option and
refuse the call. gdbus runs under LC_ALL=C.UTF-8, so its own errors
("Timeout was reached") read the same under any locale; an error the
Shell answers ("No such method", "Object does not exist") is written
in the Shell's locale, which the client's does not change: only its
D-Bus error name and the names it quotes are the same everywhere
(Reply.lacks).
The Reply's stdout and stderr are stripped: gdbus ends its error with
a newline, which a journal line quoting it would turn into an empty
line. The callers read the reply the way their method answers.

shell_call() is the same client for GNOME Shell's own extension
service, org.gnome.Shell.Extensions (InstallRemoteExtension,
EnableExtension), which the doctor's repairs call: those methods are
GNOME's, not the ERPLibre Home extension's contract."""

import os
import re
import subprocess
from dataclasses import dataclass

DEST = "org.gnome.Shell"
# The extension's GNOME uuid, and the version of its contract the deck
# relies on (CONTRACT.md, What the deck relies on, item 2): the newest
# methods the deck calls are those of that version.
EXTENSION_UUID = "erplibre-home@technolibre.ca"
EXTENSION_CONTRACT = "1.10"
PATH = "/org/gnome/Shell/Extensions/ERPLibreHome"
IFACE = "org.gnome.Shell.Extensions.ERPLibreHome"
SHELL_EXTENSIONS_DEST = "org.gnome.Shell.Extensions"
SHELL_EXTENSIONS_PATH = "/org/gnome/Shell/Extensions"
SHELL_EXTENSIONS_IFACE = "org.gnome.Shell.Extensions"
# The D-Bus error name of a missing method, interface or object; its
# message is translated, the name is not.
UNKNOWN_METHOD = "org.freedesktop.DBus.Error.UnknownMethod"
# How long the extension's object may vanish while it hot reloads: a
# failure of that kind is an alert only once it outlasts this delay.
GRACE_SEC = 10.0
# The subprocess outlives gdbus's own timeout by this much, so the
# answer is gdbus's error rather than a killed process.
SUBPROCESS_MARGIN_SEC = 5


def string_literal(text):
    """`text` as a GVariant string literal, which gdbus decodes back to
    exactly `text`: single-quoted, backslash and single quote escaped,
    control characters as \\uXXXX; other characters pass as they are."""
    out = []
    for ch in text:
        if ch in "\\'":
            out.append("\\" + ch)
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return "'" + "".join(out) + "'"


def _arg(value):
    return string_literal(value) if isinstance(value, str) else str(value)


def parse_string_tuple(output):
    """The string of a gdbus answer of the form ('...',), or None.

    GVariant single-quoted strings escape only backslash and single
    quote; double quotes from JSON content pass through."""
    s = output.strip()
    if not (s.startswith("('") and s.endswith("',)")):
        return None
    inner = s[2:-3]
    # \x00 holds the place of \\ so it is not unescaped twice.
    return (
        inner.replace("\\\\", "\x00")
        .replace("\\'", "'")
        .replace("\x00", "\\")
    )


@dataclass(frozen=True)
class Reply:
    returncode: int | None
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self):
        return self.returncode == 0

    @property
    def true(self):
        """Exit 0 and a `true` in the answer, as `(true,)`."""
        return self.ok and "true" in self.stdout.lower()

    @property
    def string(self):
        return parse_string_tuple(self.stdout) if self.ok else None

    def lacks(self, method):
        """The object answers that it has no method `method`: an
        extension older than the method. The test holds in any locale:
        the error is UnknownMethod and quotes `method` itself, where an
        object or an interface gone gives the same error name quoting
        the object's path or the interface's name instead."""
        return (
            not self.ok
            and UNKNOWN_METHOD in self.stderr
            and re.search(rf"\b{re.escape(method)}\b", self.stderr)
            is not None
        )


def call(method, *args, timeout=3):
    return _gdbus_call(DEST, PATH, IFACE, method, args, timeout)


def shell_call(method, *args, timeout=3):
    """call() on org.gnome.Shell.Extensions. InstallRemoteExtension
    answers once the user has answered GNOME's consent dialog: give it a
    timeout of minutes."""
    return _gdbus_call(
        SHELL_EXTENSIONS_DEST, SHELL_EXTENSIONS_PATH,
        SHELL_EXTENSIONS_IFACE, method, args, timeout,
    )


def _gdbus_call(dest, path, iface, method, args, timeout):
    argv = [
        "gdbus", "call", "--session",
        "--timeout", str(max(1, int(timeout))),
        "--dest", dest,
        "--object-path", path,
        "--method", f"{iface}.{method}",
    ]
    values = [_arg(a) for a in args]
    if any(v.startswith("-") for v in values):
        argv.append("--")
    argv += values
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True,
            timeout=timeout + SUBPROCESS_MARGIN_SEC,
            env=dict(os.environ, LC_ALL="C.UTF-8"),
        )
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return Reply(None, "", str(exc))
    return Reply(
        done.returncode,
        (done.stdout or "").strip(),
        (done.stderr or "").strip(),
    )


def available():
    """The extension is loaded: introspection lists TileWindow."""
    try:
        done = subprocess.run(
            [
                "gdbus", "introspect", "--session",
                "--dest", DEST,
                "--object-path", PATH,
            ],
            capture_output=True, text=True, timeout=3,
        )
        return "TileWindow" in done.stdout
    except Exception:
        return False
