"""strix-battery: Linux battery and sleep manager for the ASUS ROG Strix Go 2.4 headset.

This module is the package's public surface and its CLI entry point; the layers
below it live in `battery`, `device`, `icon` and `tray`.
"""

import argparse
import json
import sys

from .battery import (
    DEFAULT_DISCHARGE_CURVE,
    DISCHARGE_CURVE_ENV_VAR,
    load_discharge_curve,
    mv_to_percent,
    parse_discharge_curve,
)
from .device import (
    ASUS_VID,
    BATTERY_DISPLAY_DEADBAND_PERCENT,
    CHARGING_FLAG,
    ERROR_OFFLINE,
    ERROR_PERMISSION,
    HEADSET_ATTEMPTS,
    HEADSET_CHARGING_BYTE,
    HEADSET_CHARGING_FULL_MV,
    HEADSET_CHARGING_LIFT_MV,
    HEADSET_CHARGING_VALUE,
    HEADSET_ERROR,
    HEADSET_HEADER,
    HEADSET_LEVEL_LOW,
    HEADSET_LEVEL_STEPS,
    HEADSET_PACKET_LENGTH,
    HEADSET_REPORT_ID,
    HEADSET_REQUEST,
    HEADSET_SLEEP_SECONDS,
    HEADSET_VOLTAGE_LSB,
    HEADSET_VOLTAGE_MSB,
    HIDIOCGFEATURE_64,
    HIDIOCGRAWINFO,
    HIDIOCSFEATURE_64,
    LOW_BATTERY_NOTIFY_PERCENT,
    LOW_BATTERY_REARM_PERCENT,
    MAX_SLEEP_MINUTES,
    NOISE_REDUCTION_SUB_COMMAND,
    NOTIFY_TIMEOUT_SECONDS,
    OFFSET_CHARGING,
    OFFSET_SLEEP_LSB,
    OFFSET_SLEEP_MSB,
    OFFSET_SLEEP_SECONDS_LSB,
    OFFSET_SLEEP_SECONDS_MSB,
    OFFSET_VOLUME_LSB,
    OFFSET_VOLUME_MSB,
    QUERY_PACKET,
    REPLY_MARKER,
    SLEEP_PACKET_COMMAND,
    STRIX_PIDS,
    StrixDevice,
    build_sleep_packet,
    decode_status,
    headset_level_from_voltage,
    noise_reduction_state_path,
    offline_message,
    validate_sleep_minutes,
)
from .icon import pil_to_qpixmap, render_tray_icon
from .service import (
    ServiceInstallError,
    install_service,
    render_service_unit,
    resolve_tray_command,
    service_unit_dir,
)
from .tray import (
    HEADSET_ICON,
    NOISE_REDUCTION_ICON,
    SLEEP_ICON,
    _run_qt_app_with_sigint_shutdown,
    run_pyqt_tray,
    start_tray,
)

# Process exit codes, so a panel script can tell "the headset is not there"
# from "the program crashed". Waybar and Polybar modules key on these.
EXIT_OK = 0
EXIT_OFFLINE = 1
EXIT_USAGE = 2
# Setup is not a headset verdict, so it must not reuse 1 or 2.
EXIT_SERVICE_FAILED = 3

__all__ = [
    "ASUS_VID",
    "BATTERY_DISPLAY_DEADBAND_PERCENT",
    "CHARGING_FLAG",
    "DEFAULT_DISCHARGE_CURVE",
    "DISCHARGE_CURVE_ENV_VAR",
    "ERROR_OFFLINE",
    "ERROR_PERMISSION",
    "EXIT_OFFLINE",
    "EXIT_OK",
    "EXIT_SERVICE_FAILED",
    "EXIT_USAGE",
    "HEADSET_ATTEMPTS",
    "HEADSET_CHARGING_BYTE",
    "HEADSET_CHARGING_FULL_MV",
    "HEADSET_CHARGING_LIFT_MV",
    "HEADSET_CHARGING_VALUE",
    "HEADSET_ERROR",
    "HEADSET_HEADER",
    "HEADSET_ICON",
    "HEADSET_LEVEL_LOW",
    "HEADSET_LEVEL_STEPS",
    "HEADSET_PACKET_LENGTH",
    "HEADSET_REPORT_ID",
    "HEADSET_REQUEST",
    "HEADSET_SLEEP_SECONDS",
    "HEADSET_VOLTAGE_LSB",
    "HEADSET_VOLTAGE_MSB",
    "HIDIOCGFEATURE_64",
    "HIDIOCGRAWINFO",
    "HIDIOCSFEATURE_64",
    "LOW_BATTERY_NOTIFY_PERCENT",
    "LOW_BATTERY_REARM_PERCENT",
    "MAX_SLEEP_MINUTES",
    "NOISE_REDUCTION_ICON",
    "NOISE_REDUCTION_SUB_COMMAND",
    "NOTIFY_TIMEOUT_SECONDS",
    "OFFSET_CHARGING",
    "OFFSET_SLEEP_LSB",
    "OFFSET_SLEEP_MSB",
    "OFFSET_SLEEP_SECONDS_LSB",
    "OFFSET_SLEEP_SECONDS_MSB",
    "OFFSET_VOLUME_LSB",
    "OFFSET_VOLUME_MSB",
    "QUERY_PACKET",
    "REPLY_MARKER",
    "SLEEP_ICON",
    "SLEEP_PACKET_COMMAND",
    "STRIX_PIDS",
    "ServiceInstallError",
    "StrixDevice",
    "_run_qt_app_with_sigint_shutdown",
    "build_sleep_packet",
    "decode_status",
    "headset_level_from_voltage",
    "install_service",
    "load_discharge_curve",
    "main",
    "mv_to_percent",
    "noise_reduction_state_path",
    "offline_message",
    "parse_discharge_curve",
    "pil_to_qpixmap",
    "render_json_status",
    "render_service_unit",
    "render_text_status",
    "render_tray_icon",
    "resolve_tray_command",
    "run_pyqt_tray",
    "service_unit_dir",
    "start_tray",
    "validate_sleep_minutes",
]


def render_json_status(st: dict | None) -> str:
    """Render the single JSON line a panel script consumes.

    Returned rather than printed so the exact bytes are assertable in a test.
    """
    if not st:
        return json.dumps({"status": "offline", "text": "Headset offline"})
    charge_str = " (Charging)" if st["charging"] else ""
    return json.dumps(
        {
            "status": "online",
            "percentage": st["percentage"],
            "voltage": st["voltage"],
            "charging": st["charging"],
            "sleep_min": st["sleep_min"],
            "text": f"%{st['percentage']}{charge_str}",
        }
    )


def render_text_status(st: dict) -> str:
    """Render the human-facing report. The offline case is an error, not a report.

    The returned string ends with a newline, so callers must print it
    with end="" instead of a bare print().
    """
    state = "Charging" if st["charging"] else "On battery"
    return (
        "--- ROG Strix Go 2.4 Status ---\n"
        f"Battery: {st['percentage']}% ({st['voltage']} mV)\n"
        f"Power status: {state}\n"
        f"Sleep timer: {st['sleep_min']} minutes\n"
        f"Device node: {st['path']}\n"
    )


def main():
    parser = argparse.ArgumentParser(
        description="ASUS ROG Strix Go 2.4 - Battery and sleep manager"
    )
    parser.add_argument(
        "-t", "--tray", action="store_true", help="Start the system tray application"
    )
    parser.add_argument(
        "-j",
        "--json",
        action="store_true",
        help="Print JSON output for Waybar or desktop panels",
    )
    parser.add_argument(
        "--install-service",
        action="store_true",
        help="Install and enable a systemd user service for the tray",
    )
    parser.add_argument(
        "-s",
        "--set-sleep",
        type=int,
        metavar="MINUTES",
        help=f"Set the automatic sleep timer (0-{MAX_SLEEP_MINUTES} minutes; 0 = disabled)",
    )
    parser.add_argument(
        "-n",
        "--noise-reduction",
        choices=["on", "off"],
        metavar="STATE",
        help="Set the microphone AI noise reduction (on or off)",
    )
    args = parser.parse_args()

    if args.install_service:
        try:
            unit_path = install_service()
        except ServiceInstallError as exc:
            print(f"Error: {exc}")
            sys.exit(EXIT_SERVICE_FAILED)
        print(f"Service unit written to {unit_path}")
        print("Enabled and started for the current session.")
        print("Logs: journalctl --user -u strix-battery -f")
        return

    device = StrixDevice()

    if args.tray:
        start_tray(device)
        return

    if args.set_sleep is not None:
        # An out-of-range value is a caller error, not a device problem, so it
        # gets argparse's usage-error format and exit 2. Only a value that
        # validated but could not be delivered is a reachability failure.
        try:
            validate_sleep_minutes(args.set_sleep)
        except ValueError as exc:
            parser.error(str(exc))

        if not device.set_sleep(args.set_sleep):
            print("Error: Headset receiver could not be reached.")
            sys.exit(EXIT_OFFLINE)
        print(f"Sleep timer set to {args.set_sleep} minutes.")
        return

    if args.noise_reduction is not None:
        enabled = args.noise_reduction == "on"
        if device.set_noise_reduction(enabled):
            print(
                "Microphone noise reduction on."
                if enabled
                else "Microphone noise reduction off."
            )
        else:
            print("Error: Headset receiver could not be reached.")
            sys.exit(EXIT_OFFLINE)
        return

    st = device.query()

    if args.json:
        print(render_json_status(st))
        if not st:
            sys.exit(EXIT_OFFLINE)
        return

    if not st:
        print("ROG Strix Go 2.4 receiver or headset is offline/out of range.")
        sys.exit(EXIT_OFFLINE)

    print(render_text_status(st), end="")
