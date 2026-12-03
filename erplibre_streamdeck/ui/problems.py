# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""The key labels and colours of the problems, probes and repairs the
Surveillance pages and the doctor's confirmation page show.

The labels are English, two short lines at most, and go through
i18n.t() when painted. An id without a label of its own gets one built
from the id."""

from erplibre_streamdeck.ui import colors

# The groups of ERPLibre's doctor catalogue, in its order: one
# Surveillance key each, shown even before any probe.
GROUPS = (
    "extension", "tracker", "service", "settings", "tools", "translator",
    "hooks",
)
GROUP_LABELS = {
    "extension": "EXT",
    "tracker": "TRACKER",
    "service": "SERVICE",
    "settings": "CONFIG",
    "tools": "TOOLS",
    "translator": "TRANSL",
    "hooks": "HOOKS",
}
PROBLEM_LABELS = {
    "home_not_installed": "NO\nHOME",
    "extension_not_loaded": "EXT\nUNLOAD",
    "extension_hot_reload_copy": "HOT\nCOPY",
    "extension_disabled": "EXT\nOFF",
    "extension_error": "EXT\nERROR",
    "extension_dbus_missing": "NO\nD-BUS",
    "extension_contract_old": "EXT\nOLD",
    "journal_unreadable": "NO\nJOURNAL",
    "indicators_failed": "INDIC\nFAILED",
    "tracker_absent": "NO\nTRACKER",
    "tracker_disabled": "TRACKER\nOFF",
    "tracker_error": "TRACKER\nERROR",
    "tracker_api_changed": "TRACKER\nAPI?",
    "streamdeck_level_missing": "DECK\nLEVEL",
    "udev_rule_missing": "NO\nUDEV",
    "deck_program_missing": "NO\nPROGRAM",
    "unit_missing": "NO\nUNIT",
    "deck_program_unknown": "PROGRAM\n?",
    "deck_lock_held": "DECK\nLOCKED",
    "unit_start_limit": "START\nLIMIT",
    "unit_stopped": "UNIT\nSTOPPED",
    "no_deck_plugged": "NO\nDECK",
    "unit_state_unreadable": "UNIT\n?",
    "service_other_checkout": "OTHER\nCOPY",
    "games_value_invalid": "GAMES\nVALUE",
    "plugins_off_unknown": "PLUGINS\nOFF?",
    "session_refresh_invalid": "REFRESH\nVALUE",
    "settings_json_invalid": "BAD\nJSON",
    "no_terminal": "NO\nTERM",
    "zenity_missing": "NO\nZENITY",
    "wpctl_missing": "NO\nWPCTL",
    "bluetoothctl_missing": "NO\nBTCTL",
    "translator_deps": "TRANSL\nDEPS",
    "claude_hook_missing": "CLAUDE\nHOOK",
    "mpv_wrapper_missing": "MPV\nWRAPPER",
}
# One line each: the OK key of a runnable repair reads "OK" above it.
REPAIR_LABELS = {
    "home_install": "INSTALL",
    "streamdeck_install": "INSTALL",
    "suggested_extensions": "ALL EXT",
    "install_terminal": "INSTALL",
    "install_zenity": "INSTALL",
    "install_wpctl": "INSTALL",
    "install_bluetoothctl": "INSTALL",
    "translator_doctor": "CHECK",
    "translator_install_whisper": "WHISPER",
    "claude_hooks_install": "HOOKS",
    "tracker_install": "TRACKER",
    "tracker_enable": "ENABLE",
    "extension_enable": "ENABLE",
    "extension_hot_exit": "CLOSE",
    "extension_reload": "RELOAD",
    "unit_start": "START",
    "unit_reset_start": "RESET",
    "unit_restart": "RESTART",
    "relogin": "RELOGIN",
}
# The face of a manual repair without a label of its own.
MANUAL_LABEL = "READ"
LABEL_LINE = 7


def _from_id(ident):
    """A label built from an id: its first two words, upper case, cut
    to LABEL_LINE characters each."""
    words = [w for w in ident.replace(".", "_").split("_") if w][:2]
    return "\n".join(w[:LABEL_LINE].upper() for w in words) or "?"


def group_label(group):
    """The label of a Surveillance key: a catalogue group's, or the
    plugin id of a group plugin.<id>."""
    if group in GROUP_LABELS:
        return GROUP_LABELS[group]
    if group.startswith("plugin."):
        return group[len("plugin."):][:LABEL_LINE].upper()
    return _from_id(group)


def problem_label(problem_id):
    return PROBLEM_LABELS.get(problem_id) or _from_id(problem_id)


def repair_label(repair):
    if repair["id"] in REPAIR_LABELS:
        return REPAIR_LABELS[repair["id"]]
    if repair["kind"] == "manual":
        return MANUAL_LABEL
    return repair["id"].split("_")[0][:LABEL_LINE].upper()


STATE_COLORS = {
    "broken": colors.SURV_BROKEN,
    "degraded": colors.SURV_DEGRADED,
    "ok": colors.SURV_OK,
    "unknown": colors.SURV_UNKNOWN,
    "info": colors.SURV_UNKNOWN,
}


def state_color(state):
    return STATE_COLORS.get(state, colors.SURV_UNKNOWN)


def worst(severities):
    """"broken" when one is, else "degraded" when one is, else None."""
    severities = set(severities)
    for severity in ("broken", "degraded"):
        if severity in severities:
            return severity
    return None
