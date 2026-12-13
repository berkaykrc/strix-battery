"""systemd user unit for the tray: render it, and install it.

The unit is generated at install time instead of shipped as a template: the
console script and the clone live at machine-specific paths, and a wrong
`ExecStart` fails only at the next login, with no output to read.
"""

import os
import pathlib

SERVICE_NAME = "strix-battery.service"


def service_unit_dir() -> pathlib.Path:
    """Where the user unit goes. An empty XDG_CONFIG_HOME counts as unset."""
    config_home = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = pathlib.Path(config_home) if config_home else pathlib.Path.home() / ".config"
    return base / "systemd" / "user"


def render_service_unit(exec_start: str) -> str:
    """Render the unit text. systemd splits ExecStart on spaces unless quoted."""
    binary = f'"{exec_start}"' if " " in exec_start else exec_start
    return (
        "[Unit]\n"
        "Description=ASUS ROG Strix Go 2.4 battery tray\n"
        "PartOf=graphical-session.target\n"
        "After=graphical-session.target\n"
        "\n"
        "[Service]\n"
        "Type=exec\n"
        f"ExecStart={binary} --tray\n"
        "Restart=on-failure\n"
        "RestartSec=3\n"
        "TimeoutStopSec=5\n"
        "\n"
        "[Install]\n"
        "WantedBy=graphical-session.target\n"
    )
