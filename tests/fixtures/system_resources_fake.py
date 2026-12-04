# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Test double of ERPLibre's script/todo/system_resources.py: the names
the Resources plugin calls (plugins/resources.REQUIRED), with fixed,
invented answers.

A test copies this file to <fake checkout>/script/todo/
system_resources.py. METRICS holds fifteen metrics, enough to page on
every deck geometry but the XL; one is N/A, one is a GPU frequency, one
the open file descriptors (FD) of a process, with its pid. fraction()
and level() follow the shared module's rules: the share of [low, high],
ok below the metric's "warn" (WARN by default), warn below its "crit"
(CRIT by default), crit above.

The detail pages and the power key: DETAIL_KINDS, Details (fixed rows
per kind; a process row's CPU share is None on the first read of a
Details, as in the shared module), power_profile_metric, which reads
POWER["active"], and set_power_profile, which records each call in
POWER["calls"] and fails with POWER["fail"] when it is set. A module
without these names is an ERPLibre checkout older than them."""

ORDER = (
    "cpu", "ram", "disk", "net", "io", "cpu_temp", "gpu", "gpu_mem",
    "gpu_temp", "internet", "fd", "power", "swap", "gpu_power",
)
WARN = 0.60
CRIT = 0.85
GIB = 1 << 30


def metric(ident, kind, label, value, low=0.0, high=100.0, unit="%",
           text=None, device="", **extra):
    available = value is not None
    if text is None:
        text = f"{value:.0f}%" if available else "N/A"
    return {
        "id": ident, "kind": kind, "label": label, "value": value,
        "low": low, "high": high, "unit": unit, "text": text,
        "available": available, "device": device, **extra,
    }


def fraction(m):
    v, low, high = m.get("value"), m.get("low"), m.get("high")
    if v is None or low is None or high is None or high <= low:
        return None
    return max(0.0, min(1.0, (v - low) / (high - low)))


def level(m):
    part = fraction(m)
    if part is None:
        return "na"
    if part >= m.get("crit", CRIT):
        return "crit"
    if part >= m.get("warn", WARN):
        return "warn"
    return "ok"


def sort_metrics(metrics):
    rank = {k: i for i, k in enumerate(ORDER)}
    return sorted(metrics, key=lambda m: rank.get(m["kind"], len(ORDER)))


METRICS = [
    metric("cpu", "cpu", "CPU", 23),
    metric("ram", "ram", "RAM", 11.2 * GIB, 0, 16 * GIB, "B", "70%"),
    metric("disk:/", "disk", "DISK", 91 * GIB, 0, 100 * GIB, "B", "91%",
           device="/"),
    metric("disk:/home", "disk", "DISK", 200 * GIB, 0, 500 * GIB, "B",
           "40%", device="/home"),
    metric("disk:/srv/archive", "disk", "DISK", 10 * GIB, 0, 400 * GIB,
           "B", "3%", device="/srv/archive"),
    metric("net", "net", "NET", 2_500_000, 0, 125_000_000, "B/s",
           "2.6M/s", device="eth0", rx=2_500_000, tx=120_000),
    metric("io:sda", "io", "IO", None, device="sda"),
    metric("io:nvme0n1", "io", "IO", 12, text="8.0M/s",
           device="nvme0n1", rate=8_388_608),
    metric("cpu_temp", "cpu_temp", "TEMP", 61, 0, 100, "°C", "61°"),
    metric("gpu", "gpu", "GPU MHz", 450, 0, 1300, "MHz", "450"),
    metric("gpu_mem", "gpu_mem", "VRAM", 3 * GIB, 0, 4 * GIB, "B", "75%"),
    metric("gpu_temp", "gpu_temp", "GPU °C", 88, 0, 100, "°C", "88°"),
    metric("fd", "fd", "FD", 82, text="82%", device="worker", pid=4242,
           opened=840, soft=1024, warn=0.60, crit=0.80),
    metric("swap", "swap", "SWAP", 0.5 * GIB, 0, 8 * GIB, "B", "6%"),
    metric("gpu_power", "gpu_power", "GPU W", 30, 0, 150, "W", "30W"),
]


class Sampler:
    def __init__(self, proc="/proc", sys="/sys", repo_root=".",
                 clock=None):
        self.repo_root = repo_root

    def sample(self):
        return sort_metrics([dict(m) for m in METRICS])


# Each read advances 100 jiffies, 63 of them idle: 37 % between reads.
_TICKS = [0]


def read_cpu_times(proc="/proc"):
    _TICKS[0] += 1
    return (_TICKS[0] * 63, _TICKS[0] * 100)


def cpu_percent(prev, cur):
    if not prev or not cur or cur[1] <= prev[1]:
        return None
    return round(100 * (1 - (cur[0] - prev[0]) / (cur[1] - prev[1])))


def has_nvidia(sys="/sys"):
    return False


def nvidia_metrics(run=None, timeout=5, which=None):
    return None


# What internet_metric() answers; a test sets it.
INTERNET = {"state": "full"}


def internet_metric(run=None, timeout=5, which=None):
    state = INTERNET["state"]
    if state is None:
        return None
    text, value = {
        "full": ("OK", 0),
        "limited": ("LIMITED", 70),
        "none": ("OFFLINE", 100),
    }.get(state, ("N/A", None))
    return metric("internet", "internet", "WEB", value, text=text,
                  state=state)


# ------------------------------------------------------------- details

DETAIL_KINDS = (
    "cpu", "ram", "cpu_temp", "gpu_temp", "swap", "gpu", "gpu_mem", "disk",
)
MIB = 1 << 20
# Processes: (pid, comm, CPU share once measured, RSS).
PROCESSES = [
    (101, "builder", 92.0, 1.5 * GIB),
    (102, "browser", 41.0, 3.2 * GIB),
    (103, "editor", 7.0, 0.9 * GIB),
    (104, "player", 3.0, 0.2 * GIB),
    (105, "shell", 0.0, 12 * MIB),
    (106, "indexer", 1.0, 2.4 * GIB),
    (107, "mailer", 0.0, 0.6 * GIB),
    (108, "notes", 0.0, 0.1 * GIB),
    (109, "chat", 2.0, 0.8 * GIB),
]
# Set by a test: needs_command() answers it for "gpu" and "gpu_mem".
NEEDS_COMMAND = {"value": False}


class Details:
    def __init__(self, proc="/proc", sys="/sys", clock=None, run=None,
                 which=None, repo_root="."):
        self.reads = []

    def sorts(self, kind):
        return ("cpu", "mem") if kind in ("cpu", "ram") else ()

    def needs_command(self, kind):
        return kind in ("gpu", "gpu_mem") and NEEDS_COMMAND["value"]

    def read(self, kind, sort=None, commands=False):
        first = not any(k in ("cpu", "ram") for k, _, _ in self.reads)
        self.reads.append((kind, sort, commands))
        if kind in ("cpu", "ram"):
            return self._processes(kind, sort, first)
        if kind in ("cpu_temp", "gpu_temp"):
            return [
                metric(f"temp:{chip}:{label}", kind, label, value, 0, 100,
                       "°C", f"{value}°", device=chip)
                for chip, label, value in (
                    ("chipa", "Core 1", 71), ("chipa", "Core 0", 64),
                    ("zone2", "zone2", 48), ("radio", "radio", 39),
                )
            ]
        if kind == "swap":
            return [
                metric("swap:file", "swap", "SWAP", 0.5 * GIB, 0, 8 * GIB,
                       "B", "512M", device="swapfile"),
                metric("zram:zram0", "swap", "ZRAM", 1 * GIB, 0, 4 * GIB,
                       "B", "1.0G", device="zram0", compressed=256 * MIB,
                       ram=270 * MIB, ratio=4.0, algorithm="zstd"),
            ]
        if kind in ("gpu", "gpu_mem"):
            rows = [("compositor", 2001, 380 * MIB),
                    ("browser", 102, 210 * MIB)]
            if commands:
                rows.append(("trainer", 3001, 900 * MIB))
            rows.sort(key=lambda r: -r[2])
            total = sum(r[2] for r in rows)
            return [
                metric(f"gpu:{pid}", kind, comm, used, 0, total, "B",
                       f"{used // MIB}M", device="gfx", pid=pid)
                for comm, pid, used in rows
            ]
        if kind == "disk":
            return [dict(m) for m in METRICS if m["kind"] == "disk"]
        return []

    def _processes(self, kind, sort, first):
        sort = sort or ("mem" if kind == "ram" else "cpu")
        if sort == "cpu" and not first:
            ranked = sorted(PROCESSES, key=lambda p: (-p[2], p[0]))
        else:
            ranked = sorted(PROCESSES, key=lambda p: (-p[3], p[0]))
        rows = []
        for pid, comm, cpu, rss in ranked:
            cpu = None if first else cpu
            ident = f"proc:{pid}"
            if sort == "cpu":
                text = "N/A" if cpu is None else f"{cpu:.0f}%"
                rows.append(metric(ident, kind, comm, cpu, 0, 100, "%", text,
                                   pid=pid, cpu=cpu, rss=rss))
            else:
                rows.append(metric(ident, kind, comm, rss, 0, 16 * GIB, "B",
                                   f"{rss / GIB:.1f}G", pid=pid, cpu=cpu,
                                   rss=rss))
        return rows


# --------------------------------------------------------------- power

POWER_PROFILES = ("power-saver", "balanced", "performance")
POWER_SHORT = {"power-saver": "ECO", "balanced": "BAL",
               "performance": "PERF"}
# What power_profile_metric() reads and set_power_profile() changes; a
# test sets "active" (None: no powerprofilesctl) and "fail".
POWER = {"active": "balanced", "fail": None, "calls": []}


def power_profile_metric(run=None, timeout=5, which=None):
    active = POWER["active"]
    if active is None:
        return None
    if active == "broken":
        return metric("power", "power", "POWER", None, state=None,
                      profiles=list(POWER_PROFILES))
    value = {"power-saver": 0, "balanced": 50, "performance": 75}[active]
    return metric("power", "power", "POWER", value,
                  text=POWER_SHORT[active], state=active,
                  profiles=list(POWER_PROFILES))


def set_power_profile(name, run=None, timeout=5):
    if name not in POWER_PROFILES:
        return f"unknown profile {name}"
    POWER["calls"].append(name)
    if POWER["fail"]:
        return POWER["fail"]
    POWER["active"] = name
    return None
