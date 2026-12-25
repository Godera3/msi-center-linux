"""
Hardware monitoring for MSI laptops.
Aggregates data from msi-ec, hwmon, nvidia-smi, and other sources.
"""

import subprocess
import time

from pathlib import Path
from typing import Optional, Dict, List, Any
from dataclasses import dataclass
from .ec import MSIECController, ThermalData
from .power import PowerController, BatteryInfo


def _read_proc_stat_cores() -> List[List[int]]:
    cores = []
    with open("/proc/stat") as f:
        for line in f:
            if not line.startswith("cpu") or line.startswith("cpu "):
                continue
            parts = line.split()
            if len(parts) >= 8:
                cores.append([int(x) for x in parts[1:8]])
    return cores


def _sample_cpu_utilization(interval: float = 0.15) -> List[float]:
    try:
        first = _read_proc_stat_cores()
        time.sleep(interval)
        second = _read_proc_stat_cores()
    except Exception:
        return []
    utils = []
    for a, b in zip(first, second):
        deltas = [y - x for x, y in zip(a, b)]
        total = sum(deltas)
        idle = deltas[3] + (deltas[4] if len(deltas) > 4 else 0)
        utils.append(round(100.0 * (total - idle) / total, 1) if total > 0 else 0.0)
    return utils


@dataclass
class GPUMetrics:
    """NVIDIA GPU metrics from nvidia-smi."""
    temperature: int          # Celsius
    utilization: int          # Percent
    memory_used: int          # MB
    memory_total: int         # MB
    power_draw: float         # Watts
    power_limit: float        # Watts
    clock_graphics: int       # MHz
    clock_memory: int         # MHz
    fan_speed: Optional[int]  # Percent — None when the GPU reports no fan sensor


@dataclass
class CPUMetrics:
    """CPU metrics from hwmon/cpufreq."""
    temperature: int          # Celsius (package)
    core_temps: List[int]     # Per-core temps
    frequency: List[int]      # Per-core MHz
    utilization: List[float]  # Per-core percent
    package_power: float      # Watts (if available)


@dataclass
class SystemMetrics:
    """Complete system metrics snapshot."""
    thermal: ThermalData
    battery: BatteryInfo
    gpu: Optional[GPUMetrics]
    cpu: Optional[CPUMetrics]
    timestamp: float


class HardwareMonitor:
    """Aggregates hardware metrics from multiple sources."""
    
    def __init__(self, 
                 ec: Optional[MSIECController] = None,
                 power: Optional[PowerController] = None):
        self.ec = ec or MSIECController()
        self.power = power or PowerController(self.ec)
        self._nvidia_available = self._check_nvidia()
        self._hwmon_paths = self._find_hwmon()
        # nvidia-smi takes ~100-300 ms per call; caching keeps the GUI thread
        # (2 s refresh) from stuttering the whole desktop.
        self._gpu_cache: tuple = (0.0, None)  # (timestamp, GPUMetrics|None)
    
    def _check_nvidia(self) -> bool:
        """Check if nvidia-smi is available."""
        try:
            subprocess.run(["nvidia-smi", "--version"], 
                          capture_output=True, check=True)
            return True
        except Exception:
            return False
    
    def _find_hwmon(self) -> Dict[str, Path]:
        """Find hwmon directories for CPU sensors."""
        hwmon = {}
        base = Path("/sys/class/hwmon")
        if base.exists():
            for hw in base.iterdir():
                name_file = hw / "name"
                if name_file.exists():
                    name = name_file.read_text().strip().lower()
                    if any(x in name for x in ["coretemp", "k10temp", "zenpower", "cpu"]):
                        hwmon["cpu"] = hw
                    elif "nvidia" in name or "gpu" in name:
                        hwmon["gpu"] = hw
                    elif "msi" in name:
                        hwmon["msi"] = hw  # msi_wmi_platform: real fan RPM inputs
        return hwmon

    def _msi_fan_rpms(self) -> tuple:
        """CPU and GPU fan RPM from msi_wmi_platform hwmon.
        On MS-1585: fan1 = CPU fan, fan2 = GPU fan.
        Returns (cpu_fan_rpm, gpu_fan_rpm) with 0 for unavailable."""
        hw = self._hwmon_paths.get("msi")
        cpu_rpm = gpu_rpm = 0
        if hw:
            try:
                fan1 = hw / "fan1_input"
                fan2 = hw / "fan2_input"
                if fan1.exists():
                    cpu_rpm = int(fan1.read_text().strip())
                if fan2.exists():
                    gpu_rpm = int(fan2.read_text().strip())
            except Exception:
                pass
        return cpu_rpm, gpu_rpm
    
    def get_gpu_metrics(self) -> Optional[GPUMetrics]:
        """Get NVIDIA GPU metrics via nvidia-smi (cached 10 s)."""
        if not self._nvidia_available:
            return None
        import time
        ts, cached = self._gpu_cache
        if cached is not None and time.time() - ts < 10.0:
            return cached
        try:
            # Query all metrics in one call
            result = subprocess.run([
                "nvidia-smi",
                "--query-gpu=temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw,power.limit,clocks.gr,clocks.mem,fan.speed",
                "--format=csv,noheader,nounits"
            ], capture_output=True, text=True, check=True, timeout=2)
            
            vals = result.stdout.strip().split(", ")
            def parse_val(v, default, conv):
                return conv(v) if v not in ("N/A", "[N/A]") else default
            # nvidia-smi answers fan.speed with "[N/A]" on laptops with no
            # controllable fan readout. parse_val's default-0 contract suits
            # temperature/power, but a 0 here would paint a fake "0%" dial —
            # surface it as None so the dashboard shows "no sensor" instead.
            fan_raw = vals[8].replace("%", "").strip()
            try:
                fan_speed = None if fan_raw in ("N/A", "[N/A]", "") else int(fan_raw)
            except ValueError:
                fan_speed = None
            metrics = GPUMetrics(
                temperature=parse_val(vals[0], 0, int),
                utilization=parse_val(vals[1], 0, int),
                memory_used=parse_val(vals[2], 0, int),
                memory_total=parse_val(vals[3], 0, int),
                power_draw=parse_val(vals[4], 0.0, float),
                power_limit=parse_val(vals[5], 0.0, float),
                clock_graphics=parse_val(vals[6], 0, int),
                clock_memory=parse_val(vals[7], 0, int),
                fan_speed=fan_speed,
            )
            self._gpu_cache = (time.time(), metrics)
            return metrics
        except Exception:
            return None
    
    def get_cpu_metrics(self) -> Optional[CPUMetrics]:
        """Get CPU metrics from hwmon and cpufreq."""
        hwmon_path = self._hwmon_paths.get("cpu")
        if not hwmon_path:
            return None
        
        try:
            # Read temperatures
            core_temps = []
            pkg_temp = 0
            for temp_file in hwmon_path.glob("temp*_input"):
                try:
                    temp = int(temp_file.read_text().strip()) // 1000  # millidegrees
                    label_file = hwmon_path / temp_file.name.replace("_input", "_label")
                    if label_file.exists():
                        label = label_file.read_text().strip().lower()
                        if "package" in label or "pkg" in label:
                            pkg_temp = temp
                        else:
                            core_temps.append(temp)
                    else:
                        core_temps.append(temp)
                except Exception:
                    pass
            
            # Read frequencies
            frequencies = []
            cpu_base = Path("/sys/devices/system/cpu")
            freq_files = sorted(
                cpu_base.glob("cpu[0-9]*/cpufreq/scaling_cur_freq"),
                key=lambda p: int(p.parts[-3][3:]),
            )
            for freq_file in freq_files:
                try:
                    frequencies.append(int(freq_file.read_text().strip()) // 1000)  # kHz to MHz
                except Exception:
                    pass
            
            # Per-core utilization as a delta over ~150ms (not the since-boot average)
            utilizations = _sample_cpu_utilization()
            
            return CPUMetrics(
                temperature=pkg_temp or (core_temps[0] if core_temps else 0),
                core_temps=core_temps,
                frequency=frequencies,
                utilization=utilizations,
                package_power=0.0,  # Requires RAPL/MSR access
            )
        except Exception:
            return None
    
    def get_thermal_data(self) -> ThermalData:
        """Get thermal data from msi-ec."""
        return self.ec.get_thermal_data()
    
    def get_battery_info(self) -> BatteryInfo:
        """Get battery information."""
        return self.power.get_battery_info()
    
    def get_all_metrics(self) -> SystemMetrics:
        """Get complete system metrics snapshot."""
        import time
        return SystemMetrics(
            thermal=self.get_thermal_data(),
            battery=self.get_battery_info(),
            gpu=self.get_gpu_metrics(),
            cpu=self.get_cpu_metrics(),
            timestamp=time.time(),
        )
    
    def get_summary(self) -> Dict[str, Any]:
        """Get a summary dict suitable for display/UI."""
        thermal = self.get_thermal_data()
        battery = self.get_battery_info()
        gpu = self.get_gpu_metrics()
        cpu = self.get_cpu_metrics()
        
        cpu_fan_rpm, gpu_fan_rpm = self._msi_fan_rpms()
        return {
            "cpu": {
                "temp": thermal.cpu_temp,
                "fan_rpm": cpu_fan_rpm if cpu_fan_rpm > 0 else thermal.cpu_fan_rpm,
                "core_temps": cpu.core_temps if cpu else [],
                "frequencies": cpu.frequency if cpu else [],
                "utilization": cpu.utilization if cpu else [],
            },
            "gpu": {
                "temp": thermal.gpu_temp,
                "fan_rpm": gpu_fan_rpm if gpu_fan_rpm > 0 else thermal.gpu_fan_rpm,
                "fan_pct": gpu.fan_speed if gpu else None,
                "nvidia_temp": gpu.temperature if gpu else None,
                "utilization": gpu.utilization if gpu else None,
                "memory_used": gpu.memory_used if gpu else None,
                "memory_total": gpu.memory_total if gpu else None,
                "power_draw": gpu.power_draw if gpu else None,
                "clock_graphics": gpu.clock_graphics if gpu else None,
                "clock_memory": gpu.clock_memory if gpu else None,
            },
            "battery": {
                "percent": battery.capacity_percent,
                "status": battery.status,
                "capacity_now": battery.capacity_now_mah,
                "capacity_full": battery.capacity_full_mah,
                "units": battery.units,
                "health": battery.health_percent,
                "cycles": battery.cycle_count,
                "time_to_full": self.power.time_to_full,
                "time_to_empty": self.power.time_to_empty,
            },
            "ec": {
                "shift_mode": self.ec.shift_mode.value,
                "fan_mode": self.ec.fan_mode.value,
                "cooler_boost": self.ec.cooler_boost,
                "super_battery": self.ec.super_battery,
                "fn_key_side": self.ec.fn_key_side,
                "fn_win_swapped": self.ec.fn_win_swapped,
                "webcam_enabled": self.ec.webcam_enabled,
            },
        }