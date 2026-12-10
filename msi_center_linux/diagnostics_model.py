"""MSI Center for Linux — Diagnostics data model (pure Python, no Qt).

Parses the raw dict from msi_center_linux.diagnostics.collect() into typed
values, computes the health score, and persists the last boot times.
"""

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HISTORY_MAX = 10

_UNIT_SECONDS = {"us": 1e-6, "µs": 1e-6, "ms": 1e-3, "s": 1.0,
                 "min": 60.0, "h": 3600.0, "d": 86400.0}
# "min" and "ms" must precede "s" so "1min" / "5ms" never match as "1"/"5" + junk.
_TOKEN = re.compile(r"(\d+(?:\.\d+)?)\s*(us|µs|ms|min|s|h|d)\b")
_PHASE = re.compile(r"((?:\d+(?:\.\d+)?\s*(?:us|ms|min|s)\s*)+)\(([^)]+)\)")


# ───────────────────────── parsing ─────────────────────────

def parse_duration(text: str) -> Optional[float]:
    """'1min 2.5s' -> 62.5, '345ms' -> 0.345, no tokens -> None."""
    tokens = _TOKEN.findall(text or "")
    if not tokens:
        return None
    return sum(float(v) * _UNIT_SECONDS[u] for v, u in tokens)


def _boot_out(boot: Any) -> str:
    if isinstance(boot, dict):
        return boot.get("out") or ""
    return str(boot or "")


def parse_boot_total(boot: Any) -> Optional[float]:
    """Total boot seconds from `systemd-analyze time` ('… = 18.6s')."""
    for line in _boot_out(boot).splitlines():
        if "Startup finished" in line and "=" in line:
            return parse_duration(line.rsplit("=", 1)[1])
    return None


def parse_boot_phases(boot: Any) -> List[Tuple[str, float]]:
    """[('firmware', 5.2), ('loader', 3.1), ('kernel', 4.2), ('userspace', 6.1)]"""
    out = []
    for line in _boot_out(boot).splitlines():
        if "Startup finished" not in line:
            continue
        for dur, label in _PHASE.findall(line):
            secs = parse_duration(dur)
            if secs is not None:
                out.append((label.strip(), secs))
    return out


def parse_blame(lines: Optional[List[str]]) -> List[Tuple[str, float]]:
    """['6.123s NetworkManager-wait-online.service', …] -> [(unit, seconds)]."""
    out = []
    for line in lines or []:
        parts = line.split()
        if len(parts) < 2:
            continue
        secs = parse_duration(" ".join(parts[:-1]))
        if secs is not None:
            out.append((parts[-1], secs))
    return out


@dataclass
class FailedUnit:
    name: str
    load: str = ""
    active: str = ""
    sub: str = ""
    description: str = ""


def parse_failed(text: Optional[str]) -> List[FailedUnit]:
    """`systemctl --failed --no-legend` lines (may start with '●' or '*')."""
    units = []
    for raw in (text or "").splitlines():
        line = raw.strip().lstrip("●*○").strip()
        if not line:
            continue
        p = line.split(None, 4)
        units.append(FailedUnit(p[0], *(p[1:4] + [""] * (3 - len(p[1:4]))),
                                description=p[4] if len(p) > 4 else ""))
    return units


def parse_top_memory(lines: Optional[List[str]]) -> List[Tuple[int, str]]:
    """['RSS COMMAND', '2201344 firefox', …] -> [(rss_kb, command)]; header skipped."""
    out = []
    for line in lines or []:
        p = line.strip().split(None, 1)
        if len(p) == 2 and p[0].isdigit():
            out.append((int(p[0]), p[1]))
    return out


def smart_devices(smart: Any) -> Dict[str, str]:
    """The dict of drive -> health line, or {} when smartctl is missing (str)."""
    return dict(smart) if isinstance(smart, dict) else {}


def smart_passed(health: str) -> bool:
    return "PASSED" in (health or "").upper() or "OK" == (health or "").strip().upper()


# ───────────────────────── health score ─────────────────────────

def grade(score: int) -> str:
    if score >= 90:
        return "Excellent"
    if score >= 75:
        return "Good"
    if score >= 50:
        return "Fair"
    return "Poor"


def compute_health(d: Dict[str, Any]) -> Tuple[int, List[Tuple[str, int]]]:
    """(score 0..100, [(reason, penalty)]) — every deduction is explained."""
    penalties: List[Tuple[str, int]] = []

    boot = parse_boot_total(d.get("boot"))
    if boot is not None:
        if boot > 30:
            penalties.append((f"Slow boot ({boot:.0f}s)", 20))
        elif boot > 15:
            penalties.append((f"Boot a bit slow ({boot:.0f}s)", 10))

    failed = len(parse_failed(d.get("failed_system")))
    if failed:
        penalties.append((f"{failed} failed system unit{'s' if failed != 1 else ''}",
                          min(failed * 10, 30)))

    for dev, health in smart_devices(d.get("smart")).items():
        if not smart_passed(health):
            penalties.append((f"SMART not passed on {dev}", 15))

    used = (d.get("disk_root") or {}).get("used_percent")
    if used is not None:
        if used > 90:
            penalties.append((f"Root disk {used:.0f}% full", 15))
        elif used > 80:
            penalties.append((f"Root disk {used:.0f}% full", 5))

    mem = (d.get("memory") or {}).get("used_percent")
    if mem is not None:
        if mem > 90:
            penalties.append((f"Memory {mem:.0f}% used", 10))
        elif mem > 80:
            penalties.append((f"Memory {mem:.0f}% used", 5))

    score = max(0, 100 - sum(p for _r, p in penalties))
    return score, penalties


# ───────────────────────── boot history ─────────────────────────

def history_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "msi-center-linux" / "diagnostics_history.json"


def _boot_id() -> int:
    """Kernel boot time (epoch s): identical for every scan within one boot."""
    try:
        with open("/proc/stat") as f:
            for line in f:
                if line.startswith("btime"):
                    return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return 0


def load_history(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    try:
        with open(path or history_path()) as f:
            data = json.load(f)
        return [e for e in data if isinstance(e, dict) and "boot_s" in e][-HISTORY_MAX:]
    except (OSError, ValueError, TypeError):
        return []


def record_boot(boot_s: Optional[float], path: Optional[Path] = None,
                boot_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """Store this boot's total once (re-scans update it), keep the last 10.
    Never raises: history is a nice-to-have. Returns the current list."""
    path = path or history_path()
    hist = load_history(path)
    if boot_s is None:
        return hist
    bid = _boot_id() if boot_id is None else boot_id
    entry = {"boot_id": bid, "boot_s": round(float(boot_s), 2), "ts": int(time.time())}
    hist = [e for e in hist if e.get("boot_id") != bid or bid == 0] + [entry]
    hist = hist[-HISTORY_MAX:]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w") as f:
            json.dump(hist, f)
        os.replace(tmp, path)
    except OSError:
        pass
    return hist


# ───────────────────────── one-shot bundle for the page ─────────────────────────

@dataclass
class DiagSnapshot:
    raw: Dict[str, Any]
    boot_total: Optional[float] = None
    phases: List[Tuple[str, float]] = field(default_factory=list)
    blame: List[Tuple[str, float]] = field(default_factory=list)
    failed_system: List[FailedUnit] = field(default_factory=list)
    failed_user: List[FailedUnit] = field(default_factory=list)
    smart: Dict[str, str] = field(default_factory=dict)
    smart_note: str = ""
    top_memory: List[Tuple[int, str]] = field(default_factory=list)
    score: int = 100
    penalties: List[Tuple[str, int]] = field(default_factory=list)
    history: List[Dict[str, Any]] = field(default_factory=list)
    scanned_at: float = 0.0


def build_snapshot(raw: Dict[str, Any], persist: bool = True) -> DiagSnapshot:
    """Run on the worker thread (it touches the disk for the history file)."""
    s = DiagSnapshot(raw=raw, scanned_at=time.time())
    s.boot_total = parse_boot_total(raw.get("boot"))
    s.phases = parse_boot_phases(raw.get("boot"))
    s.blame = parse_blame(raw.get("blame"))
    s.failed_system = parse_failed(raw.get("failed_system"))
    s.failed_user = parse_failed(raw.get("failed_user"))
    s.smart = smart_devices(raw.get("smart"))
    if isinstance(raw.get("smart"), str):
        s.smart_note = raw["smart"]
    s.top_memory = parse_top_memory(raw.get("top_memory"))
    s.score, s.penalties = compute_health(raw)
    s.history = record_boot(s.boot_total) if persist else load_history()
    return s