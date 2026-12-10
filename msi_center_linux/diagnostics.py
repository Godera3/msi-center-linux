"""
System diagnostics — the Linux equivalent of MSI Center's "System Tools".

Read-only except where noted. Never modifies the system.
"""

import os
import shutil
import subprocess
from typing import Dict, Any, List, Optional


def _run(cmd: List[str], timeout: int = 15) -> Dict[str, Any]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           check=False, timeout=timeout)
        return {"ok": r.returncode == 0, "out": r.stdout.strip(), "err": r.stderr.strip()}
    except FileNotFoundError:
        return {"ok": False, "out": "", "err": f"{cmd[0]} not installed"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "out": "", "err": "timed out"}


def _meminfo() -> Dict[str, int]:
    info = {}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                key, _, rest = line.partition(":")
                parts = rest.split()
                if parts:
                    info[key] = int(parts[0])  # kB
    except OSError:
        pass
    return info


def collect() -> Dict[str, Any]:
    result: Dict[str, Any] = {}

    # Boot timing
    result["boot"] = _run(["systemd-analyze", "time"])
    result["blame"] = _run(["systemd-analyze", "blame", "--no-pager"])["out"].splitlines()[:10]

    # Failed units (system + user)
    result["failed_system"] = _run(
        ["systemctl", "--failed", "--no-legend", "--no-pager"])["out"]
    result["failed_user"] = _run(
        ["systemctl", "--user", "--failed", "--no-legend", "--no-pager"])["out"]

    # Journal size
    result["journal"] = _run(["journalctl", "--disk-usage"])["out"]

    # Memory / swap
    mem = _meminfo()
    if mem:
        total = mem.get("MemTotal", 0)
        avail = mem.get("MemAvailable", 0)
        result["memory"] = {
            "total_mb": total // 1024,
            "available_mb": avail // 1024,
            "used_percent": round(100.0 * (total - avail) / total, 1) if total else None,
            "swap_total_mb": mem.get("SwapTotal", 0) // 1024,
            "swap_free_mb": mem.get("SwapFree", 0) // 1024,
        }

    # Root filesystem
    du = shutil.disk_usage("/")
    result["disk_root"] = {
        "total_gb": round(du.total / 1e9, 1),
        "used_gb": round(du.used / 1e9, 1),
        "free_gb": round(du.free / 1e9, 1),
        "used_percent": round(100.0 * du.used / du.total, 1),
    }

    # SMART health. smartctl needs root; the polkit rule allows read-only
    # invocations (-H) passwordless, so try pkexec first and fall back.
    if shutil.which("smartctl"):
        for dev in _nvme_devices():
            r = _run(["pkexec", "/usr/sbin/smartctl", "-H", dev])
            if not r["ok"]:
                r = _run(["smartctl", "-H", dev])
            health = next((l for l in r["out"].splitlines()
                           if "result" in l.lower() or "PASSED" in l.upper()),
                          r["out"].splitlines()[-1] if r["out"] else r["err"])
            result.setdefault("smart", {})[dev] = health.strip()
    else:
        result["smart"] = "smartctl not installed (sudo apt install smartmontools)"

    # Failed systemd services count, top memory processes
    result["top_memory"] = _run(
        ["bash", "-c", "ps -eo rss,comm --sort=-rss | head -6"])["out"].splitlines()

    return result


def _nvme_devices() -> List[str]:
    import re
    devs = []
    for f in os.listdir("/dev"):
        # whole disks only: nvme0n1 yes, nvme0n1p1 (partition) no
        if re.fullmatch(r"nvme\d+n\d+", f):
            devs.append(os.path.join("/dev", f))
    return sorted(set(devs)) or ["/dev/nvme0n1"]


def format_text(d: Dict[str, Any]) -> str:
    lines = ["=== Boot ==="]
    lines.append(d["boot"]["out"] or d["boot"]["err"])
    lines.append("")
    lines.append("=== Slowest boot units ===")
    lines.extend(d.get("blame") or ["(unavailable)"])
    lines.append("")
    lines.append("=== Failed system units ===")
    lines.append(d.get("failed_system") or "(none)")
    lines.append("")
    lines.append("=== Failed user units ===")
    lines.append(d.get("failed_user") or "(none)")
    lines.append("")
    lines.append("=== Journal disk usage ===")
    lines.append(d.get("journal") or "(unavailable)")
    if "memory" in d:
        m = d["memory"]
        lines += ["", "=== Memory ===",
                  f"RAM: {m['used_percent']}% used ({m['available_mb']} MB available of {m['total_mb']} MB)",
                  f"Swap: {m['swap_free_mb']} MB free of {m['swap_total_mb']} MB"]
    dr = d["disk_root"]
    lines += ["", "=== Disk / ===",
              f"{dr['used_gb']} GB used of {dr['total_gb']} GB ({dr['used_percent']}%), {dr['free_gb']} GB free"]
    if d.get("smart"):
        lines += ["", "=== SMART ==="]
        if isinstance(d["smart"], dict):
            for dev, health in d["smart"].items():
                lines.append(f"{dev}: {health}")
        else:
            lines.append(str(d["smart"]))
    if d.get("top_memory"):
        lines += ["", "=== Top memory consumers (RSS KB, command) ==="] + d["top_memory"]
    return "\n".join(lines)


class Diagnostics:
    """Thin OO wrapper so the CLI and GUI share one code path."""

    def collect(self) -> Dict[str, Any]:
        return collect()

    def format_text(self, data: Optional[Dict[str, Any]] = None) -> str:
        return format_text(data or collect())
