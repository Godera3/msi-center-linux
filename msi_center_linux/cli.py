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
from .display import DisplayController
from .diagnostics import Diagnostics


def str2bool(s: str) -> bool:
    s = s.lower()
    if s in ("1", "true", "on", "yes"):
        return True
    if s in ("0", "false", "off", "no"):
        return False
    raise argparse.ArgumentTypeError(f"expected true/false, got {s!r}")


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
        start = args.charge_start
        if start is None:
            start = max(0, args.charge_limit - 5)  # sensible default margin
        ok, detail = power.set_charge_threshold(start, args.charge_limit)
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

        last = None

        def report(s):
            nonlocal last
            if "error" in s:
                print(f"error: {s['error']}")
                last = None
                return
            # The governor polls every 5 s. Log the initial state and each
            # target/mode transition, not the same steady reading 17k times a
            # day.
            sig = (s["target"], s["fan_mode"], s["cooler_boost"],
                   bool(s.get("manual_override")))
            if not s.get("changed") and sig == last:
                return
            last = sig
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
        if k.endswith(("_s", "_n")):   # time/count guards, not temperatures
            continue
        print(f"  {k}: {v}°C")
    print("Boost cycle guards: dwell {}s · confirm {} cool samples · cooldown {}s".format(
        DEFAULT_POLICY["cooler_boost_dwell_s"],
        DEFAULT_POLICY["cooler_boost_confirm_n"],
        DEFAULT_POLICY["cooler_boost_cooldown_s"]))
    print("\nUse --watch to run the governor, --once to apply one evaluation.")
    return 0


def cmd_keyboard(args) -> int:
    kb = KeyboardBacklight()
    names = {0: "Off", 1: "Low", 2: "Medium", 3: "High"}

    def label(level: int) -> str:
        return f"{names.get(level, f'Level {level}')} ({level})"

    if args.level is not None:
        kb.set_level(BacklightLevel(args.level))
        print(f"Backlight set to {label(int(args.level))}")
    elif args.increase:
        print(f"Backlight increased to {label(kb.increase())}")
    elif args.decrease:
        print(f"Backlight decreased to {label(kb.decrease())}")
    elif args.toggle:
        print(f"Backlight toggled to {label(kb.toggle())}")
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
    elif args.apply_active:
        result = mgr.apply_active()
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            if result["ok"]:
                print(f"Applied active scenario: {mgr._active}")
            else:
                print(f"No active scenario applied: {result.get('error')}")
        # No saved custom scenario is a normal first-boot state, not a
        # service failure; the fan governor still starts from the live EC.
        if not result["ok"] and result.get("error") == "no active scenario":
            return 0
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
        try:
            display, feature, value = int(args.ddc_set[0]), args.ddc_set[1], int(args.ddc_set[2])
        except ValueError:
            print("error: --ddc-set DISPLAY and VALUE must be integers", file=sys.stderr)
            return 2
        ok, detail = cc.ddcutil_set(display, feature, value)
        print(detail)
        return 0 if ok else 1
    if args.ddc_get:
        try:
            display, feature = int(args.ddc_get[0]), args.ddc_get[1]
        except ValueError:
            print("error: --ddc-get DISPLAY must be an integer", file=sys.stderr)
            return 2
        out = cc.ddcutil_get(display, feature)
        print(out or "ddcutil unavailable or query failed")
        return 0
    if args.ddc_summary:
        for d in cc.ddc_summary(force=True):
            print(f"Display {d['id']}: {d['manufacturer']} {d['model']} "
                  f"(serial {d['serial']}, bus {d['i2c_bus']}, "
                  f"connector {d['drm_connector']}, VCP {d['vcp_version']})")
            b = d.get("brightness") or {}
            c = d.get("contrast") or {}
            if b:
                print(f"  brightness (0x10): {b.get('cur')}/{b.get('max')}")
            if c:
                print(f"  contrast   (0x12): {c.get('cur')}/{c.get('max')}")
        return 0
    if args.ddc_brightness is not None:
        try:
            display = int(args.ddc_brightness[0])
            pct = int(args.ddc_brightness[1])
        except (ValueError, IndexError):
            print("error: --ddc-brightness DISPLAY PCT (e.g. --ddc-brightness 1 60)",
                  file=sys.stderr)
            return 2
        ok, detail = cc.ddc_set_brightness(display, pct)
        print(detail)
        return 0 if ok else 1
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


def cmd_display(args) -> int:
    dc = DisplayController()

    if args.brightness is not None:
        try:
            pct = dc.set_brightness_percent(args.brightness)
        except (RuntimeError, ValueError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        print(f"Brightness set to {pct}% ({dc.brightness}/{dc.max_brightness})")
        return 0

    if args.set_mode:
        if not args.output or not args.mode:
            print("error: --set-mode needs --output NAME and --mode WxH (see --list)",
                  file=sys.stderr)
            return 2
        try:
            dc.set_mode(args.output, args.mode, args.rate)
        except RuntimeError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        print(f"Set {args.output} to {args.mode}"
              + (f" @ {args.rate:g} Hz" if args.rate else ""))
        return 0

    if args.arrangement is not None:
        if args.arrangement == "":
            print(f"Arrangement: {dc.arrangement()}")
            return 0
        try:
            now = dc.set_arrangement(args.arrangement)
        except (RuntimeError, ValueError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        print(f"Arrangement set to {args.arrangement} (now: {now})")
        return 0

    status = dc.status()
    if args.json:
        print(json.dumps(status, indent=2))
        return 0
    if args.list:
        for o in status["outputs"]:
            if not o["connected"]:
                print(f"{o['name']}: disconnected")
                continue
            state = "connected, ACTIVE" if o.get("enabled") else "connected, OFF"
            prim = " (primary)" if o.get("primary") else ""
            print(f"{o['name']}: {state}{prim}")
            for m in o["modes"]:
                flags = ("*" if m["current"] else " ") + ("+" if m["preferred"] else " ")
                print(f"    {m['mode']:<12} {m['rate']:7.2f} Hz  {flags}")
        return 0
    if status["backlight_device"]:
        print(f"Brightness: {status['brightness_percent']}% "
              f"({status['brightness']}/{status['max_brightness']} on {status['backlight_device']})")
    else:
        print("Brightness: no sysfs backlight device found")
    if status.get("arrangement"):
        print(f"Arrangement: {status['arrangement']} "
              "(external-only | internal-only | extended | mirror)")
    outs = [o for o in status["outputs"] if o["connected"]]
    if outs:
        for o in outs:
            cur = next((m for m in o["modes"] if m["current"]), None)
            state = "active" if o.get("enabled") else "OFF"
            print(f"Output {o['name']}: {state}"
                  + (f" {cur['mode']} @ {cur['rate']:g} Hz" if cur else ""))
    else:
        print("Outputs: xrandr unavailable or no connected outputs (Wayland?)")
    print("Use --list for all modes, --brightness PCT, --set-mode with --output/--mode/--rate, "
          "--arrangement MODE")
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
    p.add_argument("--cooler-boost", type=str2bool, help="true/false")
    p.add_argument("--super-battery", type=str2bool, help="true/false")
    p.add_argument("--webcam", type=str2bool, help="true/false")
    p.add_argument("--fn-win-swap", type=str2bool,
                   help="true=swap Fn/Win, false=factory order")
    p.set_defaults(func=cmd_ec)

    p = sub.add_parser("thermal", help="CPU/GPU temps and fan RPM")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_thermal)

    p = sub.add_parser("battery", help="Battery info and charge control")
    p.add_argument("--charge-limit", type=int, metavar="PCT",
                   help="set stop threshold %% (uses TLP if available, else kernel sysfs)")
    p.add_argument("--charge-start", type=int, default=None, metavar="PCT",
                   help="start threshold %% for --charge-limit (default: limit-5)")
    p.add_argument("--super-battery", type=str2bool)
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
    p.add_argument("--apply-active", action="store_true",
                   help="Re-apply the saved active scenario (used at boot)")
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
    p.add_argument("--ddc-summary", action="store_true",
                   help="Detect DDC displays and read brightness/contrast (slow, ~1s)")
    p.add_argument("--ddc-brightness", nargs=2, metavar=("DISPLAY", "PCT"),
                   help="Set external display brightness 0-100 %% via VCP 0x10")
    p.set_defaults(func=cmd_color)

    p = sub.add_parser("display", help="Brightness and output mode/refresh rate")
    p.add_argument("--brightness", type=int, metavar="PCT", help="Set brightness 1-100 %%")
    p.add_argument("--list", action="store_true", help="List outputs and their modes")
    p.add_argument("--set-mode", action="store_true",
                   help="Apply --output/--mode/--rate with xrandr")
    p.add_argument("--output", help="xrandr output name, e.g. HDMI-0")
    p.add_argument("--mode", help="mode, e.g. 1920x1080")
    p.add_argument("--rate", type=float, help="refresh rate in Hz, e.g. 200")
    p.add_argument("--arrangement", nargs="?", const="", metavar="MODE",
                   help="Show or set multi-monitor mode: external-only | internal-only | "
                        "extended | mirror (same cycle as Fn+F11)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_display)

    p = sub.add_parser("diagnostics", help="System diagnostics (boot, SMART, failed units)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_diagnostics)

    args = parser.parse_args()
    try:
        return args.func(args)
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
