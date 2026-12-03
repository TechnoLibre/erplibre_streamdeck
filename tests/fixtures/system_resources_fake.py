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
(CRIT by default), crit above."""

ORDER = (
    "cpu", "ram", "disk", "net", "io", "cpu_temp", "gpu", "gpu_mem",
    "gpu_temp", "internet", "fd", "swap", "gpu_power",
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
