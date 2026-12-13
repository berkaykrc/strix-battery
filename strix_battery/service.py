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
    """Render the unit text.

    systemd expands `%` inside an ExecStart path, so a clone directory named
    `100%` would silently rewrite the command and the tray would never start.
    Escape it, always quote the binary for spaces, and refuse the characters
    systemd calls "special" in an executable path (quotes, backslash, control
    characters); those produce a unit that never starts.
    """
    for char in exec_start:
        if char in "\"'\\" or ord(char) < 0x20:
            raise ServiceInstallError(
                f"the tray path contains {char!r}, which systemd refuses in "
                "ExecStart; refusing to write the unit"
            )
    quoted = exec_start.replace("%", "%%")
    return (
        "[Unit]\n"
        "Description=ASUS ROG Strix Go 2.4 battery tray\n"
        "PartOf=graphical-session.target\n"
        "After=graphical-session.target\n"
        "\n"
        "[Service]\n"
        "Type=exec\n"
        f'ExecStart="{quoted}" --tray\n'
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
    try:
        target_dir = unit_dir or service_unit_dir()
    except RuntimeError as exc:
        raise ServiceInstallError(
            f"could not find a systemd user directory: {exc}"
        ) from exc
    path = target_dir / SERVICE_NAME
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(render_service_unit(command), encoding="utf-8")
    except OSError as exc:
        raise ServiceInstallError(f"could not write the unit to {path}: {exc}") from exc

    for args in (
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "--now", SERVICE_NAME],
    ):
        try:
            result = runner(args, check=False, capture_output=True, text=True)
        except OSError as exc:
            raise ServiceInstallError(
                f"systemctl could not be run ({exc}), so the service was not "
                f"enabled.\nThe unit is at {path}. Run these by hand:\n"
                f"{MANUAL_COMMANDS}"
            ) from None
        if result.returncode != 0:
            reason = (result.stderr or "").strip() or f"exit code {result.returncode}"
            raise ServiceInstallError(
                f"systemctl failed: {reason}\n"
                f"The unit is at {path}. Run these by hand:\n{MANUAL_COMMANDS}"
            )
    return path
