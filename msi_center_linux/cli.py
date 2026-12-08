"""
CLI entry point for MSI Center Linux.
"""

import sys
import argparse
import json
from typing import Optional
from .scenarios import create_default_manager, ScenarioManager
from .ec import MSIECController, ShiftMode, FanMode
from .fan import FanController
from .power import PowerController
from .monitor import HardwareMonitor
from .keyboard import KeyboardBacklight, BacklightLevel


def cmd_ec(args) -> int:
    """EC control commands."""
    ec = MSIECController()
    
    if args.shift_mode:
        try:
            ec.shift_mode = ShiftMode(args.shift_mode)
            print(f"Shift mode set to {args.shift_mode}")
        except ValueError:
            print(f"Invalid shift mode. Available: {[m.value for m in ShiftMode]}")
            return 1
    elif args.fan_mode:
        try:
            ec.fan_mode = FanMode(args.fan_mode)
            print(f"Fan mode set to {args.fan_mode}")
        except ValueError:
            print(f"Invalid fan mode. Available: {[m.value for m in FanMode]}")
            return 1
    elif args.cooler_boost is not None:
        ec.cooler_boost = args.cooler_boost
        print(f"Cooler boost {'enabled' if args.cooler_boost else 'disabled'}")
    elif args.super_battery is not None:
        ec.super_battery = args.super_battery
        print(f"Super battery {'enabled' if args.super_battery else 'disabled'}")
    elif args.fn_key is not None:
        ec.fn_key_locked = args.fn_key
        print(f"Fn key {'locked' if args.fn_key else 'unlocked'}")
    elif args.webcam is not None:
        ec.webcam_enabled = args.webcam
        print(f"Webcam {'enabled' if args.webcam else 'disabled'}")
    elif args.win_key is not None:
        ec.win_key_locked = args.win_key
        print(f"Windows key {'locked' if args.win_key else 'unlocked'}")
    else:
        # Show status
        print(f"Shift Mode: {ec.shift_mode.value}")
        print(f"Fan Mode: {ec.fan_mode.value}")
        print(f"Cooler Boost: {'on' if ec.cooler_boost else 'off'}")
        print(f"Super Battery: {'on' if ec.super_battery else 'off'}")
        print(f"Fn Key Locked: {'yes' if ec.fn_key_locked else 'no'}")
        print(f"Webcam: {'enabled' if ec.webcam_enabled else 'disabled'}")
        print(f"Win Key Locked: {'yes' if ec.win_key_locked else 'no'}")
        print(f"FW Version: {ec.fw_version}")
        print(f"FW Date: {ec.fw_release_date}")
    return 0


def cmd_thermal(args) -> int:
    """Show thermal data."""
    ec = MSIECController()
    thermal = ec.get_thermal_data()
    
    if args.json:
        print(json.dumps({
            "cpu_temp": thermal.cpu_temp,
            "cpu_fan_rpm": thermal.cpu_fan_rpm,
            "gpu_temp": thermal.gpu_temp,
            "gpu_fan_rpm": thermal.gpu_fan_rpm,
        }))
    else:
        print(f"CPU:  {thermal.cpu_temp}°C, Fan: {thermal.cpu_fan_rpm} RPM")
        print(f"GPU:  {thermal.gpu_temp}°C, Fan: {thermal.gpu_fan_rpm} RPM")
    return 0


def cmd_battery(args) -> int:
    """Battery information and control."""
    power = PowerController()
    
    if args.charge_limit is not None:
        success = power.set_charge_threshold(90, args.charge_limit)
        print(f"Charge limit set to {args.charge_limit}%: {'ok' if success else 'failed'}")
    elif args.super_battery is not None:
        power.charge_limit_enabled = args.super_battery
        print(f"Super battery (80% limit): {'enabled' if args.super_battery else 'disabled'}")
    elif args.profile:
        success = power.set_power_profile(args.profile)
        print(f"Power profile set to {args.profile}: {'ok' if success else 'failed'}")
    else:
        info = power.get_battery_info()
        if args.json:
            print(json.dumps({
                "percent": info.capacity_percent,
                "status": info.status,
                "capacity_now_mwh": info.capacity_now,
                "capacity_full_mwh": info.capacity_full,
                "health_percent": info.health_percent,
                "cycles": info.cycle_count,
                "voltage_mv": info.voltage,
                "current_ma": info.current,
            }))
        else:
            print(f"Battery: {info.capacity_percent}% ({info.status})")
            print(f"Capacity: {info.capacity_now}/{info.capacity_full} mWh")
            print(f"Health: {info.health_percent:.1f}%")
            print(f"Cycles: {info.cycle_count}")
            print(f"Voltage: {info.voltage} mV")
            print(f"Current: {info.current} mA")
            print(f"Charge limit: {'enabled (80%)' if power.charge_limit_enabled else 'disabled'}")
            print(f"Power profile: {power.get_power_profile()}")
            if info.status == "Charging":
                ttf = power.time_to_full
                if ttf:
                    print(f"Time to full: {ttf} min")
            elif info.status == "Discharging":
                tte = power.time_to_empty
                if tte:
                    print(f"Time to empty: {tte} min")
    return 0


def cmd_fan(args) -> int:
    """Fan curve management."""
    ec = MSIECController()
    fan = FanController(ec)
    
    if args.list:
        for name, curve in fan.curves.items():
            active = " (active)" if fan.active_curve and fan.active_curve.name.lower() == name else ""
            points = ", ".join(f"{p.temp}°C:{p.speed}%" for p in curve.points)
            print(f"  {name}{active}: [{points}]")
    elif args.set_active:
        if fan.set_active_curve(args.set_active):
            print(f"Active curve set to {args.set_active}")
        else:
            print(f"Curve not found: {args.set_active}")
            return 1
    elif args.show_active:
        curve = fan.active_curve or fan.curves.get("balanced")
        if curve:
            points = ", ".join(f"{p.temp}°C:{p.speed}%" for p in curve.points)
            print(f"Active: {curve.name} [{points}]")
    else:
        print("Use --list, --set-active NAME, or --show-active")
    return 0


def cmd_keyboard(args) -> int:
    """Keyboard backlight control."""
    kb = KeyboardBacklight()
    
    if args.level is not None:
        try:
            level = BacklightLevel(args.level)
            kb.set_level(level)
            print(f"Backlight set to {level.name} ({level})")
        except ValueError:
            print(f"Invalid level. Use 0-3 (Off, Low, Medium, High)")
            return 1
    elif args.increase:
        level = kb.increase()
        print(f"Backlight increased to {level.name} ({level})")
    elif args.decrease:
        level = kb.decrease()
        print(f"Backlight decreased to {level.name} ({level})")
    elif args.toggle:
        level = kb.toggle()
        print(f"Backlight toggled to {level.name} ({level})")
    else:
        print(kb)
    return 0


def cmd_scenario(args) -> int:
    """Scenario/profile management."""
    mgr = create_default_manager()
    
    if args.list:
        for key, sc in mgr.scenarios.items():
            active = " (active)" if mgr._active == key else ""
            print(f"  {sc.name}{active}")
            print(f"    Shift: {sc.shift_mode.value}, Fan: {sc.fan_mode.value}")
            print(f"    Cooler Boost: {sc.cooler_boost}, Super Battery: {sc.super_battery}")
            if sc.fan_curve:
                print(f"    Fan Curve: {sc.fan_curve}")
            if sc.charge_limit:
                print(f"    Charge Limit: {sc.charge_limit}%")
            print(f"    {sc.description}")
    elif args.apply:
        if mgr.apply_scenario(args.apply):
            print(f"Applied scenario: {args.apply}")
        else:
            print(f"Scenario not found: {args.apply}")
            return 1
    elif args.status:
        status = mgr.get_status()
        if args.json:
            print(json.dumps(status, indent=2))
        else:
            print(f"Active: {status['active'] or 'none'}")
            print(f"Detected: {status['detected'] or 'none'}")
            print(f"Matches: {'yes' if status['matches'] else 'no'}")
            print(f"Shift Mode: {status['ec']['shift_mode']}")
            print(f"Fan Mode: {status['ec']['fan_mode']}")
            print(f"Cooler Boost: {'on' if status['ec']['cooler_boost'] else 'off'}")
            print(f"Super Battery: {'on' if status['ec']['super_battery'] else 'off'}")
    else:
        print("Use --list, --apply NAME, or --status")
    return 0


def cmd_monitor(args) -> int:
    """Full system monitoring."""
    mgr = create_default_manager()
    
    if args.watch:
        import time
        try:
            while True:
                summary = mgr.monitor.get_summary()
                print("\033[2J\033[H")  # Clear screen
                print(f"=== MSI Center Linux Monitor ===")
                print(f"CPU:  {summary['cpu']['temp']}°C @ {summary['cpu']['fan_rpm']} RPM")
                print(f"GPU:  {summary['gpu']['temp']}°C @ {summary['gpu']['fan_rpm']} RPM")
                if summary['gpu']['nvidia_temp']:
                    print(f"  NVIDIA: {summary['gpu']['nvidia_temp']}°C, {summary['gpu']['utilization']}%, {summary['gpu']['memory_used']}/{summary['gpu']['memory_total']} MB")
                print(f"Battery: {summary['battery']['percent']}% ({summary['battery']['status']})")
                print(f"Scenario: {summary['ec']['shift_mode']} / {summary['ec']['fan_mode']}")
                time.sleep(args.interval)
        except KeyboardInterrupt:
            print("\nStopped.")
    else:
        summary = mgr.monitor.get_summary()
        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            print(f"=== System Summary ===")
            print(f"CPU:  {summary['cpu']['temp']}°C, Fan: {summary['cpu']['fan_rpm']} RPM")
            if summary['cpu']['core_temps']:
                print(f"  Cores: {summary['cpu']['core_temps']}°C")
            if summary['cpu']['frequencies']:
                print(f"  Freq: {summary['cpu']['frequencies']} MHz")
            print(f"GPU:  {summary['gpu']['temp']}°C, Fan: {summary['gpu']['fan_rpm']} RPM")
            if summary['gpu']['nvidia_temp']:
                print(f"  NVIDIA: {summary['gpu']['nvidia_temp']}°C, {summary['gpu']['utilization']}%")
                print(f"  VRAM: {summary['gpu']['memory_used']}/{summary['gpu']['memory_total']} MB")
                print(f"  Power: {summary['gpu']['power_draw']:.1f}W / {summary['gpu']['power_limit']:.1f}W")
            print(f"Battery: {summary['battery']['percent']}% ({summary['battery']['status']})")
            print(f"  Health: {summary['battery']['health']:.1f}%, Cycles: {summary['battery']['cycles']}")
            print(f"Scenario: {summary['ec']['shift_mode']} / {summary['ec']['fan_mode']}")
            print(f"  Cooler Boost: {'on' if summary['ec']['cooler_boost'] else 'off'}")
            print(f"  Super Battery: {'on' if summary['ec']['super_battery'] else 'off'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="msi-center-linux",
        description="MSI Center native Linux implementation"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    
    # EC control
    p_ec = subparsers.add_parser("ec", help="EC control (shift/fan modes, cooler boost, etc.)")
    p_ec.add_argument("--shift-mode", choices=[m.value for m in ShiftMode], help="Set shift mode")
    p_ec.add_argument("--fan-mode", choices=[m.value for m in FanMode], help="Set fan mode")
    p_ec.add_argument("--cooler-boost", type=lambda x: x.lower() == "true", help="Enable/disable cooler boost")
    p_ec.add_argument("--super-battery", type=lambda x: x.lower() == "true", help="Enable/disable super battery")
    p_ec.add_argument("--fn-key", type=lambda x: x.lower() == "true", help="Lock/unlock Fn key")
    p_ec.add_argument("--webcam", type=lambda x: x.lower() == "true", help="Enable/disable webcam")
    p_ec.add_argument("--win-key", type=lambda x: x.lower() == "true", help="Lock/unlock Windows key")
    p_ec.set_defaults(func=cmd_ec)
    
    # Thermal
    p_th = subparsers.add_parser("thermal", help="Show thermal data")
    p_th.add_argument("--json", action="store_true", help="Output as JSON")
    p_th.set_defaults(func=cmd_thermal)
    
    # Battery
    p_bat = subparsers.add_parser("battery", help="Battery info and charge control")
    p_bat.add_argument("--charge-limit", type=int, help="Set charge limit % (via TLP)")
    p_bat.add_argument("--super-battery", type=lambda x: x.lower() == "true", help="Enable/disable 80% limit")
    p_bat.add_argument("--profile", choices=["performance", "balanced", "power-saver"], help="Set power profile")
    p_bat.add_argument("--json", action="store_true", help="Output as JSON")
    p_bat.set_defaults(func=cmd_battery)
    
    # Fan
    p_fan = subparsers.add_parser("fan", help="Fan curve management")
    p_fan.add_argument("--list", action="store_true", help="List all curves")
    p_fan.add_argument("--set-active", help="Set active curve by name")
    p_fan.add_argument("--show-active", action="store_true", help="Show active curve")
    p_fan.set_defaults(func=cmd_fan)
    
    # Keyboard
    p_kb = subparsers.add_parser("keyboard", help="Keyboard backlight control")
    p_kb.add_argument("--level", type=int, choices=[0,1,2,3], help="Set level (0=Off, 1=Low, 2=Medium, 3=High)")
    p_kb.add_argument("--increase", action="store_true", help="Increase brightness")
    p_kb.add_argument("--decrease", action="store_true", help="Decrease brightness")
    p_kb.add_argument("--toggle", action="store_true", help="Toggle on/off")
    p_kb.set_defaults(func=cmd_keyboard)
    
    # Scenario
    p_sc = subparsers.add_parser("scenario", help="User scenario/profile management")
    p_sc.add_argument("--list", action="store_true", help="List all scenarios")
    p_sc.add_argument("--apply", help="Apply scenario by name")
    p_sc.add_argument("--status", action="store_true", help="Show current status")
    p_sc.add_argument("--json", action="store_true", help="Output as JSON")
    p_sc.set_defaults(func=cmd_scenario)
    
    # Monitor
    p_mon = subparsers.add_parser("monitor", help="Full system monitoring")
    p_mon.add_argument("--watch", action="store_true", help="Continuous monitoring")
    p_mon.add_argument("--interval", type=float, default=2.0, help="Update interval (seconds)")
    p_mon.add_argument("--json", action="store_true", help="Output as JSON")
    p_mon.set_defaults(func=cmd_monitor)
    
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())