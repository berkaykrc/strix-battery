"""systemd user unit for the tray: render it, and install it.

The unit is generated at install time instead of shipped as a template: the
console script and the clone live at machine-specific paths, and a wrong
`ExecStart` fails only at the next login, with no output to read.
"""

import os
import pathlib
import shutil
import subprocess
import sys

SERVICE_NAME = "strix-battery.service"
MANUAL_COMMANDS = (
    f"  systemctl --user daemon-reload\n  systemctl --user enable --now {SERVICE_NAME}"
)


class ServiceInstallError(RuntimeError):
    """An install that the user has to fix or finish by hand."""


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


def resolve_tray_command(*, which=shutil.which, executable: str | None = None) -> str:
    """Find the console script. `uv run` puts it on PATH; a bare venv python does not."""
    name = SERVICE_NAME.removesuffix(".service")
    on_path = which(name)
    if on_path:
        return str(on_path)
    sibling = pathlib.Path(executable or sys.executable).with_name(name)
    if sibling.exists():
        return str(sibling)
    raise ServiceInstallError(
        "the `strix-battery` console script was not found. "
        "Run `uv sync` in the project, then try again."
    )


def install_service(
    *,
    unit_dir: pathlib.Path | None = None,
    which=shutil.which,
    executable: str | None = None,
    runner=subprocess.run,
) -> pathlib.Path:
    """Write the unit and enable it. The file stays when enabling fails."""
    command = resolve_tray_command(which=which, executable=executable)
    target_dir = unit_dir or service_unit_dir()
    path = target_dir / SERVICE_NAME
    target_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(render_service_unit(command), encoding="utf-8")

    for args in (
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "--now", SERVICE_NAME],
    ):
        try:
            result = runner(args, check=False, capture_output=True, text=True)
        except FileNotFoundError:
            raise ServiceInstallError(
                f"systemctl was not found, so the service was not enabled.\n"
                f"The unit is at {path}. Run these by hand:\n{MANUAL_COMMANDS}"
            ) from None
        if result.returncode != 0:
            reason = (result.stderr or "").strip() or f"exit code {result.returncode}"
            raise ServiceInstallError(
                f"systemctl failed: {reason}\n"
                f"The unit is at {path}. Run these by hand:\n{MANUAL_COMMANDS}"
            )
    return path
