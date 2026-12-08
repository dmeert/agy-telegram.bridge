"""Generic, zero-dependency Linux host telemetry and systemd user-service inspection."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple


def detect_host() -> Tuple[str, str]:
    """Derive (short_hostname, hardware_summary) dynamically from Linux /proc and /sys."""
    hostname = socket.gethostname().split(".")[0]
    board = "Linux host"
    for path in (Path("/proc/device-tree/model"), Path("/sys/class/dmi/id/product_name")):
        try:
            raw = path.read_bytes().rstrip(b"\x00").decode(errors="replace").strip()
            if raw and raw.lower() not in ("default string", "to be filled by o.e.m."):
                board = re.sub(r"\s+Rev\s+[\d.]+$", "", raw)
                break
        except OSError:
            continue
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            kb = int(next(line for line in f if line.startswith("MemTotal:")).split()[1])
        gb = kb / 1024 / 1024
        board += f", {round(gb) if gb >= 3 else round(gb, 1)} GB RAM"
    except (OSError, StopIteration, ValueError):
        pass
    return hostname, board


def _sample_cpu_pct(interval: float = 0.15) -> float:
    def _read() -> Tuple[int, int]:
        parts = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0].split()[1:]
        vals = [int(x) for x in parts[:8]]
        return sum(vals), vals[3] + vals[4]

    try:
        t1, i1 = _read()
        time.sleep(interval)
        t2, i2 = _read()
        dt = t2 - t1
        return max(0.0, min(100.0, (1.0 - (i2 - i1) / dt) * 100.0)) if dt > 0 else 0.0
    except OSError:
        return 0.0


def read_host_metrics() -> Dict[str, Any]:
    """Read local CPU, load, temperature, RAM, root disk, and uptime from /proc and /sys."""
    cpu_pct = _sample_cpu_pct()
    try:
        load_1m, load_5m = os.getloadavg()[:2]
    except OSError:
        load_1m, load_5m = 0.0, 0.0

    temp_c: Optional[float] = None
    try:
        temp_c = int(Path("/sys/class/thermal/thermal_zone0/temp").read_text().strip()) / 1000.0
    except (OSError, ValueError):
        pass

    mem_pct = mem_used_gb = mem_total_gb = 0.0
    try:
        mi: Dict[str, int] = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            k, _, rest = line.partition(":")
            if rest.strip():
                mi[k] = int(rest.strip().split()[0])
        total_kb = mi.get("MemTotal", 1)
        used_kb = max(0, total_kb - mi.get("MemAvailable", 0))
        mem_pct = (used_kb / total_kb) * 100.0
        mem_used_gb = used_kb / 1024 / 1024
        mem_total_gb = total_kb / 1024 / 1024
    except (OSError, ValueError):
        pass

    disk_pct = disk_free_gb = 0.0
    try:
        st = os.statvfs("/")
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        disk_pct = ((total - free) / total) * 100.0 if total else 0.0
        disk_free_gb = free / (1024 ** 3)
    except OSError:
        pass

    uptime_sec = 0.0
    try:
        uptime_sec = float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError):
        pass

    return {
        "cpu_pct": cpu_pct,
        "load_1m": load_1m,
        "load_5m": load_5m,
        "temp_c": temp_c,
        "mem_pct": mem_pct,
        "mem_used_gb": mem_used_gb,
        "mem_total_gb": mem_total_gb,
        "disk_pct": disk_pct,
        "disk_free_gb": disk_free_gb,
        "uptime_sec": uptime_sec,
    }


def read_user_services(limit: int = 12) -> Tuple[List[Dict[str, str]], List[str]]:
    """Return (active_or_loaded_services, failed_unit_names) from `systemctl --user`, gracefully empty if absent."""
    try:
        proc = subprocess.run(
            ["systemctl", "--user", "list-units", "--type=service", "--all", "--output=json"],
            capture_output=True,
            text=True,
            timeout=4,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return [], []
        units = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return [], []

    failed = [str(u.get("unit", "")) for u in units if u.get("active") == "failed"]
    running = [
        {"unit": str(u.get("unit", "")), "active": str(u.get("active", "")), "sub": str(u.get("sub", ""))}
        for u in units
        if u.get("active") in ("active", "activating", "failed")
    ]
    return running[:limit], failed
