# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Sound page, SOUND home button and the microphone indicator.

Two polls read wpctl away from the lock: the Sound page's levels and
default devices into `state().audio`, every second while the page
shows, and the microphone's into `state().mic`, every 2 s while the
home screen shows. The page and the mic key draw only from those; a
press re-reads its levels itself, so the key shows its effect at
once. Each poll writes a failing wpctl once while it repeats.

The device pickers: SINK on the Sound page opens "sound_sink", the
output devices, SRC opens "sound_source", the input devices. Key 0 is
BACK, to the Sound page, with OUT or MIC under it; the other keys list
the devices in wpctl's order, the default one in SOUND_DEFAULT, with
MORE (ui/pager.py) when they do not fit. A third poll reads both lists
from one `wpctl status` into `state().devices` ({"Sinks": [...],
"Sources": [...]}) while a picker shows, and the press that opens a
picker reads them at once, as a job. A press on a device runs `wpctl
set-default <id>` as a job, with the id of the last list read: OK and
back to the Sound page, or ERR with the reason, on the picker, with
the list read again. A press on the default device only goes back."""

import re
import subprocess
import sys

from erplibre_streamdeck.plugin import (
    PLUGIN_API, Fixture, HomeButton, KeyFace, Page, Plugin, Poll,
    RepeatLog,
)
from erplibre_streamdeck.ui import colors, pager, render
from erplibre_streamdeck.ui.text import wrap_button_label

SOUND_PAGE = "sound"
# Picker page -> the `wpctl status` section it lists, and the word
# under its BACK key.
PICKERS = {
    "sound_sink": ("Sinks", "OUT"),
    "sound_source": ("Sources", "MIC"),
}
# A device key's label: lines of so many glyphs (as on the Workspaces
# and Terminals pages).
LABEL_CHARS = 9
LABEL_LINES = 3

VOL_STEP_PCT = 5
WPCTL_SINK = "@DEFAULT_AUDIO_SINK@"
WPCTL_SOURCE = "@DEFAULT_AUDIO_SOURCE@"
# What the Sound page shows before its first poll: what a failing
# wpctl gives (sink volume, muted, source volume, muted, default sink
# and source short names).
NO_AUDIO = (None, None, None, None, "", "")
NO_MIC = (None, None)


def _log(msg):
    """Context.log's line, for the wpctl reads, which take no
    Context."""
    print(f"[erplibre-home] sound: {msg}", file=sys.stderr, flush=True)


def _wpctl_get(target, log=_log):
    """Return (volume_percent, muted) for target or (None, None) on
    error, which goes to log(msg)."""
    try:
        r = subprocess.run(
            ["wpctl", "get-volume", target],
            capture_output=True, text=True, timeout=2,
        )
        if r.returncode != 0:
            return None, None
        # Format: "Volume: 0.50" or "Volume: 0.50 [MUTED]"
        parts = r.stdout.strip().split()
        if len(parts) < 2:
            return None, None
        vol = float(parts[1])
        muted = len(parts) > 2 and "MUTED" in parts[2]
        return int(round(vol * 100)), muted
    except Exception as e:
        log(f"wpctl get-volume {target} error: {e}")
        return None, None


def _wpctl_volume_delta(target, delta_pct):
    sign = "+" if delta_pct > 0 else "-"
    try:
        r = subprocess.run(
            ["wpctl", "set-volume", "--limit", "1.5",
             target, f"{abs(delta_pct)}%{sign}"],
            capture_output=True, text=True, timeout=2,
        )
        return r.returncode == 0
    except Exception as e:
        print(f"wpctl set-volume error: {e}", file=sys.stderr, flush=True)
        return False


def _wpctl_mute_toggle(target):
    try:
        r = subprocess.run(
            ["wpctl", "set-mute", target, "toggle"],
            capture_output=True, text=True, timeout=2,
        )
        return r.returncode == 0
    except Exception as e:
        print(f"wpctl set-mute error: {e}", file=sys.stderr, flush=True)
        return False


_WPCTL_DEV_RE = re.compile(
    r"^\s*│\s+(\*\s+)?(\d+)\.\s+(.+?)\s+\[vol:"
)


def _wpctl_status(log=None):
    """The stdout of `wpctl status`, or None when it fails; with
    log(msg) given, the failure goes to it."""
    try:
        r = subprocess.run(
            ["wpctl", "status"],
            capture_output=True, text=True, timeout=2,
        )
    except Exception as e:
        if log is not None:
            log(f"wpctl status error: {e}")
        return None
    if r.returncode != 0:
        if log is not None:
            log(f"wpctl status exit {r.returncode}")
        return None
    return r.stdout


def _wpctl_list_devices(kind):
    """Parse `wpctl status` for Audio Sinks or Sources.

    kind = 'Sinks' | 'Sources'. Returns list of
    {id: int, name: str, default: bool}, ordered as printed.
    """
    return _parse_devices(_wpctl_status(), kind)


def _parse_devices(text, kind):
    """The devices of section `kind` ('Sinks' | 'Sources') of the Audio
    part of a `wpctl status` output `text`, as _wpctl_list_devices
    gives them; [] when `text` is None."""
    if text is None:
        return []
    out = []
    in_audio = False
    in_section = False
    for line in text.splitlines():
        if line.startswith("Audio"):
            in_audio = True
            continue
        if line.startswith("Video"):
            in_audio = False
            continue
        if not in_audio:
            continue
        if f"├─ {kind}:" in line:
            in_section = True
            continue
        if line.startswith(" ├─") or line.startswith(" └─"):
            in_section = False
            continue
        if in_section:
            m = _WPCTL_DEV_RE.match(line)
            if m:
                marker, id_str, name = m.groups()
                out.append({
                    "id": int(id_str),
                    "name": name.strip(),
                    "default": bool(marker),
                })
    return out


def _read_devices(log=_log):
    """Both device lists, from one `wpctl status`: {"Sinks": [...],
    "Sources": [...]}, each [] when wpctl fails. No Context, no
    lock."""
    text = _wpctl_status(log)
    return {kind: _parse_devices(text, kind)
            for kind in ("Sinks", "Sources")}


def _wpctl_set_default(device_id):
    """Make `device_id` the default device of its kind: None on
    success, else the reason, one line."""
    try:
        r = subprocess.run(
            ["wpctl", "set-default", str(device_id)],
            capture_output=True, text=True, timeout=2,
        )
    except Exception as e:
        return f"wpctl set-default {device_id} error: {e}"
    if r.returncode != 0:
        detail = " ".join((r.stderr or "").split())
        return f"wpctl set-default {device_id} exit {r.returncode}" + (
            f": {detail}" if detail else ""
        )
    return None


def short_names(names):
    """Key labels of the device `names`, in their order. Each name
    drops the words (case ignored) another name of the list also has,
    which leaves what tells it apart: "Demo Board Analog Stereo", "Demo
    Board HDMI" and "Example Speaker" give "Analog Stereo", "HDMI" and
    "Example Speaker". A name left without a word keeps all of its
    words. The words a name keeps are its own, so two labels differ
    unless two names are equal. Each label is wrapped to LABEL_LINES
    lines of LABEL_CHARS glyphs."""
    sets = [{w.casefold() for w in name.split()} for name in names]
    labels = []
    for i, name in enumerate(names):
        others = set().union(*(s for j, s in enumerate(sets) if j != i))
        own = [w for w in name.split() if w.casefold() not in others]
        labels.append(wrap_button_label(
            " ".join(own) if own else name, LABEL_CHARS, LABEL_LINES
        ))
    return labels


def _wpctl_default_short(kind):
    """Short label for the currently default device (last word, ≤ 6 chars)."""
    for d in _wpctl_list_devices(kind):
        if d["default"]:
            words = d["name"].split()
            tail = words[-1] if words else d["name"]
            return tail[:6]
    return ""


def _keys(geo):
    """Sound page keys. Needs >= 4 cols and >= 3 rows, else None. SINK
    and SRC, which open the device pickers, sit on row 0 next to BACK;
    they always exist once the deck is wide enough for the page."""
    if geo.cols < 4 or geo.rows < 3:
        return None
    return {
        "back": 0,
        "vol_down": geo.cols + 1,
        "vol_up": geo.cols + 2,
        "out_mute": geo.cols + 3,
        "mic_down": 2 * geo.cols + 1,
        "mic_up": 2 * geo.cols + 2,
        "mic_mute": 2 * geo.cols + 3,
        "sink": 1,    # row 0, col 1: opens the output picker
        "source": 2,  # row 0, col 2: opens the input picker
    }


def _read_audio(log=_log):
    """The Sound page's data, as NO_AUDIO orders it: no Context, no
    lock."""
    out_vol, out_muted = _wpctl_get(WPCTL_SINK, log)
    mic_vol, mic_muted = _wpctl_get(WPCTL_SOURCE, log)
    return (
        out_vol, out_muted, mic_vol, mic_muted,
        _wpctl_default_short("Sinks"), _wpctl_default_short("Sources"),
    )


def _read_mic(log=_log):
    """(volume, muted) of the default source."""
    return _wpctl_get(WPCTL_SOURCE, log)


# One per poll: a press reads with _log, from another thread.
_AUDIO_LOG = RepeatLog(_log, "Sound levels")
_MIC_LOG = RepeatLog(_log, "Mic level")
_DEVICES_LOG = RepeatLog(_log, "Sound devices")


def _poll_audio():
    """The page poll's read (see RepeatLog)."""
    with _AUDIO_LOG.watch() as log:
        return _read_audio(log)


def _poll_mic():
    """The mic poll's read (see RepeatLog)."""
    with _MIC_LOG.watch() as log:
        return _read_mic(log)


def _poll_devices():
    """The pickers' poll read (see RepeatLog)."""
    with _DEVICES_LOG.watch() as log:
        return _read_devices(log)


def _keeper(name):
    """A poll's store: keeps the data as state().<name>; True when it
    differs from what was kept."""

    def store(ctx, data):
        st = ctx.state()
        changed = getattr(st, name, None) != data
        setattr(st, name, data)
        return changed

    return store


_store_audio = _keeper("audio")
_store_mic = _keeper("mic")
_store_devices = _keeper("devices")


def _render(ctx):
    sk = ctx.keys
    if not sk:
        render.too_small(ctx)
        return

    (out_vol, out_muted, mic_vol, mic_muted, sink_short,
     source_short) = ctx.state().audio or NO_AUDIO

    labels = {
        sk["back"]: (colors.BACK, ctx.t("BACK")),
        sk["vol_down"]: (colors.VOL, f"VOL\n-{VOL_STEP_PCT}%"),
        sk["vol_up"]: (colors.VOL, f"VOL\n+{VOL_STEP_PCT}%"),
        sk["mic_down"]: (colors.MIC, f"MIC\n-{VOL_STEP_PCT}%"),
        sk["mic_up"]: (colors.MIC, f"MIC\n+{VOL_STEP_PCT}%"),
    }
    labels[sk["sink"]] = (colors.SOUND_TITLE, f"SINK\n{sink_short or '?'}")
    labels[sk["source"]] = (colors.MIC, f"SRC\n{source_short or '?'}")
    if out_muted:
        labels[sk["out_mute"]] = (colors.MUTE_ON, ctx.t("OUT\nMUTE"))
    else:
        out_lbl = f"OUT\n{out_vol}%" if out_vol is not None else "OUT"
        labels[sk["out_mute"]] = (colors.MUTE_OFF, out_lbl)
    if mic_muted:
        labels[sk["mic_mute"]] = (colors.MUTE_ON, ctx.t("MIC\nMUTE"))
    else:
        mic_lbl = f"MIC\n{mic_vol}%" if mic_vol is not None else "MIC"
        labels[sk["mic_mute"]] = (colors.MUTE_OFF, mic_lbl)

    for key in range(ctx.geo.total_keys):
        if key in labels:
            color, label = labels[key]
            ctx.set_key(key, color, label)
        else:
            ctx.set_key(key, colors.EMPTY, "")


def _handle(ctx, key):
    sk = ctx.keys
    if not sk:
        # Unsupported deck size: any key returns home.
        ctx.home()
        return
    if key == sk["back"]:
        ctx.home()
        return
    if key == sk["vol_down"]:
        _wpctl_volume_delta(WPCTL_SINK, -VOL_STEP_PCT)
    elif key == sk["vol_up"]:
        _wpctl_volume_delta(WPCTL_SINK, VOL_STEP_PCT)
    elif key == sk["out_mute"]:
        _wpctl_mute_toggle(WPCTL_SINK)
    elif key == sk["mic_down"]:
        _wpctl_volume_delta(WPCTL_SOURCE, -VOL_STEP_PCT)
    elif key == sk["mic_up"]:
        _wpctl_volume_delta(WPCTL_SOURCE, VOL_STEP_PCT)
    elif key == sk["mic_mute"]:
        _wpctl_mute_toggle(WPCTL_SOURCE)
    elif key == sk["sink"]:
        _open_picker(ctx, "sound_sink")
        return
    elif key == sk["source"]:
        _open_picker(ctx, "sound_source")
        return
    else:
        return
    audio = _read_audio()
    _store_audio(ctx, audio)
    # The source read also feeds the mic key: back home, it shows a
    # mute made on this page at once.
    _store_mic(ctx, audio[2:4])
    ctx.render()


# ---------------------------------------------------------- device pickers


def _open_picker(ctx, page):
    """Show the picker `page` from its first device, and read the
    device lists at once, as a job: the page shows the last list read
    meanwhile."""
    ctx.state().offset = 0
    ctx.goto(page)
    ctx.run_blocking(_read_devices, _devices_then)


def _devices_then(ctx, devices, error):
    """then() of the job that reads the device lists."""
    if error is None:
        _store_devices(ctx, devices)
    ctx.render()


def _picker_keys(geo):
    """BACK on key 0, a device on each other key; None under three
    keys (BACK, one device, MORE)."""
    if geo.total_keys < 3:
        return None
    return {"back": 0, "slots": list(range(1, geo.total_keys))}


def _picker_devices(ctx):
    """The devices of the picker shown, from the last read; [] before
    the first one."""
    kind, _word = PICKERS[ctx.page]
    return (ctx.state().devices or {}).get(kind) or []


def _render_picker(ctx):
    k = ctx.keys
    if not k:
        render.too_small(ctx)
        return
    st = ctx.state()
    _kind, word = PICKERS[ctx.page]
    devices = _picker_devices(ctx)
    faces = {
        k["back"]: KeyFace(colors.BACK, f"{ctx.t('BACK')}\n{ctx.t(word)}")
    }
    if not devices:
        faces[k["slots"][0]] = KeyFace(colors.BT_NA, ctx.t("N/A"))
    else:
        keys, more, first, index, pages = pager.paging(
            len(devices), k["slots"], st.offset
        )
        st.offset = first
        if more is not None:
            faces[more] = KeyFace(
                colors.MORE, f"{ctx.t('MORE')}\n{index + 1}/{pages}"
            )
        labels = short_names([d["name"] for d in devices])
        for key, d, label in zip(keys, devices[first:], labels[first:]):
            faces[key] = KeyFace(
                colors.SOUND_DEFAULT if d["default"]
                else colors.SOUND_DEVICE,
                label,
            )
    for key in range(ctx.geo.total_keys):
        ctx.set_key(key, faces.get(key, KeyFace(colors.EMPTY, "")))


def _handle_picker(ctx, key):
    k = ctx.keys
    if not k:
        ctx.home()
        return
    if key == k["back"]:
        ctx.goto(SOUND_PAGE)
        return
    st = ctx.state()
    devices = _picker_devices(ctx)
    keys, more, first, _, _ = pager.paging(
        len(devices), k["slots"], st.offset
    )
    if more is not None and key == more:
        st.offset = pager.next_offset(len(devices), k["slots"], st.offset)
        ctx.render()
        return
    if key not in keys or first + keys.index(key) >= len(devices):
        return
    device = devices[first + keys.index(key)]
    if device["default"]:
        ctx.goto(SOUND_PAGE)
        return
    device_id = device["id"]
    ctx.run_blocking(lambda: _set_default_job(device_id), _set_default_then)


def _set_default_job(device_id):
    """work() of a device press: `wpctl set-default`, then the device
    lists and the Sound page's levels read again, whatever the result:
    (reason or None, devices, audio). Runs outside the lock."""
    reason = _wpctl_set_default(device_id)
    return reason, _read_devices(), _read_audio()


def _set_default_then(ctx, result, error):
    """then() of a device press: the reads go into the caches (the
    source's level into the mic key's too, as a Sound page press
    does); OK and the Sound page on success, ERR with the reason on
    the picker otherwise."""
    if error is not None:
        ctx.flash(False, f"wpctl set-default failed: {error!r}")
        ctx.render()
        return
    reason, devices, audio = result
    _store_devices(ctx, devices)
    _store_audio(ctx, audio)
    _store_mic(ctx, audio[2:4])
    if reason is not None:
        ctx.flash(False, reason)
        ctx.render()
        return
    ctx.flash(True)
    if ctx.page in PICKERS:
        ctx.goto(SOUND_PAGE)
    else:
        ctx.render()


# ------------------------------------------------------------ mic fixture


def _mic_place(geo, home_keys):
    """The microphone key: first column of the last row."""
    return [(geo.rows - 1) * geo.cols] if geo.rows >= 2 else []


def _mic_face(ctx, key, index):
    """The mic status icon follows the mute state, not the translated
    label, so a translated OFF still picks the muted icon."""
    vol, muted = ctx.state().mic or NO_MIC
    if vol is None:
        return KeyFace(colors.BT_NA, ctx.t("MIC\nN/A"))
    if muted:
        return KeyFace(colors.MUTE_ON, ctx.t("MIC\nOFF"), icon="mic_off")
    return KeyFace(colors.MUTE_OFF, ctx.t("MIC\nON"), icon="mic_on")


def _mic_press(ctx, key, index):
    _wpctl_mute_toggle(WPCTL_SOURCE)
    _store_mic(ctx, _read_mic())
    ctx.render()


def _setup(ctx):
    st = ctx.state()
    st.audio = None
    st.mic = None
    st.devices = None
    st.offset = 0


def _page_shown(ctx):
    """The Sound page shows at a size that draws its levels."""
    return ctx.page == SOUND_PAGE and bool(ctx.keys)


def _picker_shown(ctx):
    """A device picker shows at a size that draws its devices."""
    return ctx.page in PICKERS and bool(ctx.keys)


def _mic_shown(ctx):
    """The home screen ("idle") shows and the mic fixture holds a key.
    The place it asks for is not enough: a keymap.json layout that
    names that key, or a deck of one row, leaves it none, and the poll
    then reads nothing no key would show."""
    return ctx.page == "idle" and bool(ctx.fixture_keys)


PLUGIN = Plugin(
    api=PLUGIN_API,
    pages=[Page(SOUND_PAGE, _keys, _render, _handle)] + [
        Page(page, _picker_keys, _render_picker, _handle_picker)
        for page in PICKERS
    ],
    home_button=HomeButton(
        40,
        face=lambda ctx: KeyFace(
            colors.SOUND_TITLE, ctx.t("SOUND"), icon="sound"
        ),
        press=lambda ctx: ctx.goto("sound"),
    ),
    fixtures=[Fixture(10, _mic_place, _mic_face, _mic_press)],
    polls=[
        Poll(1.0, _page_shown, _poll_audio, _store_audio),
        Poll(2.0, _mic_shown, _poll_mic, _store_mic),
        Poll(2.0, _picker_shown, _poll_devices, _store_devices),
    ],
    setup=_setup,
)
