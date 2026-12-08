"""
MSI Center Linux command line interface.
"""

import sys
import json
import argparse
from . import __version__
from .scenarios import create_default_manager
from .ec import MSIECController, ShiftMode, FanMode
from .fan import ThermalGovernor, DEFAULT_POLICY
from .power import PowerController
from .monitor import HardwareMonitor
from .keyboard import KeyboardBacklight, BacklightLevel
from .color import ColorController, GAMMA_PRESETS
from .diagnostics import Diagnostics


def cmd_ec(args) -> int:
    ec = MSIECController()

    if args.shift_mode:
        ec.shift_mode = ShiftMode(args.shift_mode)
        print(f"Shift mode set to {args.shift_mode}")
    elif args.fan_mode:
        ec.fan_mode = FanMode(args.fan_mode)
        print(f"Fan mode set to {args.fan_mode}")
    elif args.cooler_boost is not None:
        ec.cooler_boost = args.cooler_boost
        print(f"Cooler boost {'enabled' if args.cooler_boost else 'disabled'}")
    elif args.super_battery is not None:
        ec.super_battery = args.super_battery
        print(f"Super battery {'enabled' if args.super_battery else 'disabled'}")
    elif args.webcam is not None:
        ec.webcam_enabled = args.webcam
        print(f"Webcam {'enabled' if args.webcam else 'disabled'}")
    elif args.fn_win_swap is not None:
        ec.swap_fn_win(args.fn_win_swap)
        state = "swapped (Fn on left)" if args.fn_win_swap else "factory (Fn on right)"
        print(f"Fn/Win keys {state}")
    else:
        print(f"Shift Mode:   {ec.shift_mode.value}")
        print(f"Fan Mode:     {ec.fan_mode.value}")
        print(f"Cooler Boost: {'on' if ec.cooler_boost else 'off'}")
        print(f"Super Battery:{' on' if ec.super_battery else ' off'}")
        print(f"Webcam:       {'enabled' if ec.webcam_enabled else 'disabled'}"
              + (" (blocked by firmware)" if ec.webcam_blocked else ""))
        print(f"Fn key side:  {ec.fn_key_side}  (win: {ec.win_key_side})")
        print(f"FW Version:   {ec.fw_version} ({ec.fw_release_date})")
    return 0


def cmd_thermal(args) -> int:
    ec = MSIECController()
    t = ec.get_thermal_data()
    if args.json:
        print(json.dumps({
            "cpu_temp": t.cpu_temp, "cpu_fan_rpm": t.cpu_fan_rpm,
            "gpu_temp": t.gpu_temp, "gpu_fan_rpm": t.gpu_fan_rpm,
        }))
    else:
        print(f"CPU: {t.cpu_temp}°C, Fan: {t.cpu_fan_rpm} RPM")
        print(f"GPU: {t.gpu_temp}°C, Fan: {t.gpu_fan_rpm} RPM")
    return 0


def cmd_battery(args) -> int:
    power = PowerController()

    if args.charge_limit is not None:
        ok, detail = power.set_charge_threshold(args.charge_start, args.charge_limit)
        print(detail)
        return 0 if ok else 1
    elif args.super_battery is not None:
        power.charge_limit_enabled = args.super_battery
        print(f"Super battery (80% limit): {'enabled' if args.super_battery else 'disabled'}")
    elif args.profile:
        ok = power.set_power_profile(args.profile)
        print(f"Power profile set to {args.profile}: {'ok' if ok else 'failed'}")
        return 0 if ok else 1
    else:
        info = power.get_battery_info()
        unit = "mWh" if info.units == "energy" else "mAh"
        if args.json:
            print(json.dumps({
                "percent": info.capacity_percent, "status": info.status,
                "capacity_now": info.capacity_now_mah, "capacity_full": info.capacity_full_mah,
                "capacity_design": info.capacity_design_mah, "units": unit,
                "health_percent": info.health_percent, "cycles": info.cycle_count,
                "voltage_mv": info.voltage_mv, "current_ma": info.current_ma,
                "charge_limit_enabled": power.charge_limit_enabled,
                "thresholds": power.get_charge_thresholds(),
            }))
        else:
            print(f"Battery: {info.capacity_percent}% ({info.status})")
            print(f"Charge:  {info.capacity_now_mah}/{info.capacity_full_mah} {unit} "
                  f"(design {info.capacity_design_mah} {unit})")
            print(f"Health:  {info.health_percent:.1f}%")
            print(f"Cycles:  {info.cycle_count}")
            print(f"Voltage: {info.voltage_mv} mV")
            print(f"Current: {info.current_ma} mA")
            print(f"Charge limit: {'80% (Super Battery)' if power.charge_limit_enabled else 'disabled'}")
            thr = power.get_charge_thresholds()
            if thr:
                print(f"Thresholds:   start {thr[0]}% / stop {thr[1]}%")
            print(f"Power profile: {power.get_power_profile()}")
            if info.status == "Charging" and power.time_to_full:
                print(f"Time to full: ~{power.time_to_full} min")
            elif info.status == "Discharging" and power.time_to_empty:
                print(f"Time to empty: ~{power.time_to_empty} min")
    return 0


def cmd_fan(args) -> int:
    ec = MSIECController()

    if args.watch:
        governor = ThermalGovernor(ec, interval=args.interval,
                                    quiet_when_cool=not args.no_quiet)

        def report(s):
            if "error" in s:
                print(f"error: {s['error']}")
            else:
                print(f"cpu={s['cpu_temp']}°C -> {s['target']} "
                      f"(mode={s['fan_mode']}, boost={'on' if s['cooler_boost'] else 'off'})"
                      + (" [applied]" if s.get("changed") else ""))

        print("Thermal governor running (Ctrl+C to stop). "
          "Note: needs write access to the EC (run with sudo or the shipped polkit rule).")
        try:
            governor.run(report)
        except KeyboardInterrupt:
            print("\nStopped. Fan mode left as-is; reset with: msi-center-linux ec --fan-mode auto")
        return 0

    if args.once:
        governor = ThermalGovernor(ec, quiet_when_cool=not args.no_quiet)
        s = governor.apply_once()
        print(json.dumps(s) if args.json else
              f"cpu={s['cpu_temp']}°C -> {s['target']} (mode={s['fan_mode']}, "
              f"boost={'on' if s['cooler_boost'] else 'off'})")
        return 0

    print(f"Fan mode:     {ec.fan_mode.value}")
    print(f"Cooler Boost: {'on' if ec.cooler_boost else 'off'}")
    print("Governor thresholds:")
    for k, v in DEFAULT_POLICY.items():
        print(f"  {k}: {v}°C")
    print("\nUse --watch to run the governor, --once to apply one evaluation.")
    return 0


def cmd_keyboard(args) -> int:
    kb = KeyboardBacklight()

    if args.level is not None:
        level = BacklightLevel(args.level)
        kb.set_level(level)
        print(f"Backlight set to {level.name} ({int(level)})")
    elif args.increase:
        level = kb.increase()
        print(f"Backlight increased to {level.name} ({int(level)})")
    elif args.decrease:
        level = kb.decrease()
        print(f"Backlight decreased to {level.name} ({int(level)})")
    elif args.toggle:
        level = kb.toggle()
        print(f"Backlight toggled to {level.name} ({int(level)})")
    else:
        print(kb)
    return 0


def cmd_scenario(args) -> int:
    mgr = create_default_manager()

    if args.list:
        for key, sc in mgr.scenarios.items():
            active = " (active)" if mgr._active == key else ""
            print(f"  {sc.name}{active}")
            print(f"    Shift: {sc.shift_mode.value}, Fan: {sc.fan_mode.value}, "
                  f"Cooler Boost: {sc.cooler_boost}, Super Battery: {sc.super_battery}")
            if sc.description:
                print(f"    {sc.description}")
    elif args.apply:
        result = mgr.apply_scenario(args.apply)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            if result["ok"]:
                print(f"Applied scenario: {args.apply}")
            else:
                print(f"Failed to apply {args.apply}:")
                for step, outcome in result["steps"].items():
                    print(f"  {step}: {outcome}")
        return 0 if result["ok"] else 1
    elif args.status:
        status = mgr.get_status()
        if args.json:
            print(json.dumps(status, indent=2))
        else:
            print(f"Active:   {status['active'] or 'none'}")
            print(f"Detected: {status['detected'] or 'none'}")
            print(f"Matches:  {'yes' if status['matches'] else 'no'}")
            print(f"Shift:    {status['ec']['shift_mode']}   Fan: {status['ec']['fan_mode']}")
            print(f"Boost:    {'on' if status['ec']['cooler_boost'] else 'off'}   "
                  f"Super Battery: {'on' if status['ec']['super_battery'] else 'off'}")
            print(f"Power profile: {status['power_profile']}")
    else:
        print("Use --list, --apply NAME, or --status")
    return 0


def cmd_monitor(args) -> int:
    mgr = create_default_manager()

    if args.watch:
        import time
        try:
            while True:
                print("\033[2J\033[H", end="")
                _print_summary(mgr.monitor.get_summary())
                time.sleep(args.interval)
        except KeyboardInterrupt:
            print("\nStopped.")
        return 0

    summary = mgr.monitor.get_summary()
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        _print_summary(summary)
    return 0


def _print_summary(s):
    print("=== System Summary ===")
    print(f"CPU: {s['cpu']['temp']}°C, Fan: {s['cpu']['fan_rpm']} RPM")
    if s['cpu']['core_temps']:
        print(f"  Cores: {s['cpu']['core_temps']}°C")
    if s['cpu']['utilization']:
        avg = sum(s['cpu']['utilization']) / len(s['cpu']['utilization'])
        print(f"  Load: {avg:.1f}% avg across {len(s['cpu']['utilization'])} cores")
    print(f"GPU: {s['gpu']['temp']}°C, Fan: {s['gpu']['fan_rpm']} RPM")
    if s['gpu']['nvidia_temp'] is not None:
        print(f"  NVIDIA: {s['gpu']['nvidia_temp']}°C, {s['gpu']['utilization']}%, "
              f"VRAM {s['gpu']['memory_used']}/{s['gpu']['memory_total']} MB, "
              f"{s['gpu']['power_draw']:.1f}W")
    print(f"Battery: {s['battery']['percent']}% ({s['battery']['status']})  "
          f"health {s['battery']['health']:.1f}%  cycles {s['battery']['cycles']}")
    print(f"Scenario: {s['ec']['shift_mode']} / {s['ec']['fan_mode']}  "
          f"boost={'on' if s['ec']['cooler_boost'] else 'off'}  "
          f"super-battery={'on' if s['ec']['super_battery'] else 'off'}")


def cmd_color(args) -> int:
    cc = ColorController()

    if args.status:
        print(json.dumps(cc.status(), indent=2))
        return 0
    if args.preset:
        ok, detail = cc.apply_preset(args.preset, args.output)
        print(detail)
        return 0 if ok else 1
    if args.reset:
        ok, detail = cc.reset()
        print(detail)
        return 0 if ok else 1
    if args.ddc_set:
        display, feature, value = args.ddc_set
        ok, detail = cc.ddcutil_set(int(display), feature, int(value))
        print(detail)
        return 0 if ok else 1
    if args.ddc_get:
        display, feature = args.ddc_get
        out = cc.ddcutil_get(int(display), feature)
        print(out or "ddcutil unavailable or query failed")
        return 0
    print(cc.status())
    return 0


def cmd_diagnostics(args) -> int:
    diag = Diagnostics()
    data = diag.collect()
    if args.json:
        print(json.dumps(data, indent=2, default=str))
    else:
        print(diag.format_text(data))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="msi-center-linux",
        description="MSI Center for Linux — native control for MSI laptops",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("ec", help="EC control (shift/fan modes, toggles)")
    p.add_argument("--shift-mode", choices=[m.value for m in ShiftMode])
    p.add_argument("--fan-mode", choices=[m.value for m in FanMode])
    p.add_argument("--cooler-boost", type=lambda s: s.lower() in ("1", "true", "on", "yes"),
                   help="true/false")
    p.add_argument("--super-battery", type=lambda s: s.lower() in ("1", "true", "on", "yes"),
                   help="true/false")
    p.add_argument("--webcam", type=lambda s: s.lower() in ("1", "true", "on", "yes"),
                   help="true/false")
    p.add_argument("--fn-win-swap", type=lambda s: s.lower() in ("1", "true", "on", "yes"),
                   help="true=swap Fn/Win, false=factory order")
    p.set_defaults(func=cmd_ec)

    p = sub.add_parser("thermal", help="CPU/GPU temps and fan RPM")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_thermal)

    p = sub.add_parser("battery", help="Battery info and charge control")
    p.add_argument("--charge-limit", type=int, metavar="PCT",
                   help="set stop threshold %% (uses TLP if available, else kernel sysfs)")
    p.add_argument("--charge-start", type=int, default=76,
                   help="start threshold %% for --charge-limit (default 76)")
    p.add_argument("--super-battery", type=lambda s: s.lower() in ("1", "true", "on", "yes"))
    p.add_argument("--profile", choices=["performance", "balanced", "power-saver"])
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_battery)

    p = sub.add_parser("fan", help="Fan status and thermal governor")
    p.add_argument("--once", action="store_true", help="Evaluate once and apply")
    p.add_argument("--watch", action="store_true", help="Run the governor loop")
    p.add_argument("--interval", type=float, default=5.0, help="Governor poll seconds")
    p.add_argument("--no-quiet", action="store_true",
                   help="Never drop to silent mode (keep auto at low temps)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_fan)

    p = sub.add_parser("keyboard", help="Keyboard backlight (0-3)")
    p.add_argument("--level", type=int, choices=[0, 1, 2, 3])
    p.add_argument("--increase", action="store_true")
    p.add_argument("--decrease", action="store_true")
    p.add_argument("--toggle", action="store_true")
    p.set_defaults(func=cmd_keyboard)

    p = sub.add_parser("scenario", help="User scenarios (MSI Center profiles)")
    p.add_argument("--list", action="store_true")
    p.add_argument("--apply", metavar="NAME")
    p.add_argument("--status", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_scenario)

    p = sub.add_parser("monitor", help="Full system monitoring")
    p.add_argument("--watch", action="store_true")
    p.add_argument("--interval", type=float, default=2.0)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_monitor)

    p = sub.add_parser("color", help="Display colour (gamma presets + DDC/CI)")
    p.add_argument("--preset", choices=list(GAMMA_PRESETS), help="Apply gamma preset")
    p.add_argument("--output", help="xrandr output name (default: all connected)")
    p.add_argument("--reset", action="store_true", help="Reset gamma to neutral")
    p.add_argument("--status", action="store_true", help="Show capabilities/outputs")
    p.add_argument("--ddc-get", nargs=2, metavar=("DISPLAY", "VCP"),
                   help="Read VCP feature, e.g. --ddc-get 1 10")
    p.add_argument("--ddc-set", nargs=3, metavar=("DISPLAY", "VCP", "VALUE"),
                   help="Write VCP feature, e.g. --ddc-set 1 10 50")
    p.set_defaults(func=cmd_color)

    p = sub.add_parser("diagnostics", help="System diagnostics (boot, SMART, failed units)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_diagnostics)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
