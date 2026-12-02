# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The log windows of the ERPLibre Home extension: ShowProbeLog(probe_id,
payload_json), the log of one probe, and ShowAlertHistory(payload_json),
the recent alerts of every probe (extension contract 1.6).

A payload is {"title", "state", "summary", "entries"} for a probe log,
{"title", "entries"} for the history; an entry is {"time" (seconds
since the epoch), "severity", "message", "detail"}, plus "probe_id" and
"probe_title" in the history. The extension refuses a payload over
65536 bytes: fit() drops the oldest entries until the JSON stays under
PAYLOAD_MAX.

open_probe_log() and open_alert_history() call the extension as a job
of the calling plugin (Context.run_blocking). A window that does not
open (an older extension, the screen locked) is a journal line and,
for a probe log, an ERR flash; it is not an alert, since the alert
window is what failed."""

import json

PAYLOAD_MAX = 60000


def entry(e, with_probe=False, probe_title=""):
    """The extension's entry of an alert book history entry."""
    out = {
        "time": e["time"],
        "severity": e["severity"],
        "message": e["message"],
        "detail": e["detail"],
    }
    if with_probe:
        out["probe_id"] = e["probe_id"]
        out["probe_title"] = probe_title
    return out


def fit(payload):
    """`payload` as JSON text of at most PAYLOAD_MAX bytes: its entries,
    newest first, are dropped from the end until it fits."""
    payload = dict(payload)
    entries = sorted(
        payload.get("entries", []), key=lambda e: e["time"], reverse=True
    )
    while True:
        payload["entries"] = entries
        text = json.dumps(payload, ensure_ascii=False)
        if len(text.encode("utf-8")) <= PAYLOAD_MAX or not entries:
            return text
        entries = entries[: max(0, len(entries) * 3 // 4)]


def _shown(name):
    """then() of a log window job."""

    def then(ctx, result, error):
        if error is not None or not result:
            ctx.log(f"{name}: window not opened ({error or result!r})")
            ctx.flash(False)
        ctx.render()

    return then


def open_probe_log(ctx, probe_id, payload):
    """ShowProbeLog(probe_id, payload) as a job; True when it started."""
    text = fit(payload)
    dbus, log = ctx.dbus, ctx.log

    def work():
        r = dbus.call("ShowProbeLog", probe_id, text, timeout=5)
        if not r.true:
            log(f"ShowProbeLog: {r.stdout} {r.stderr}")
        return r.true

    return ctx.run_blocking(work, _shown("ShowProbeLog"))


def open_alert_history(ctx, payload):
    """ShowAlertHistory(payload) as a job; an extension without it only
    writes a journal line."""
    text = fit(payload)
    dbus, log = ctx.dbus, ctx.log

    def work():
        r = dbus.call("ShowAlertHistory", text, timeout=5)
        if not r.true:
            log(f"ShowAlertHistory: {r.stdout} {r.stderr}")
        return r.true

    def then(ctx, result, error):
        if error is not None or not result:
            ctx.log("ShowAlertHistory: window not opened")
        ctx.render()

    return ctx.run_blocking(work, then)
