# systemd user service for the tray — design

Status: proposed, 2026-12-13.

## Intent

`strix-battery --tray` is a Qt event loop, so it holds the terminal it starts
from. Users want the tray supervised by their desktop session instead. Ship a
command that installs a systemd **user** unit, so the tray starts with the
session, restarts when it dies, and logs to journald.

The tray is not KDE-specific: it is a Qt `QSystemTrayIcon` over
StatusNotifierItem. KDE Plasma 44 on systemd 259 is only the tested
environment; the unit targets `graphical-session.target`, which a systemd user
session reaches on KDE and on current GNOME.

## Goals

- `strix-battery --install-service` writes
  `$XDG_CONFIG_HOME/systemd/user/strix-battery.service` (default
  `~/.config/systemd/user/`), then runs `systemctl --user daemon-reload` and
  `systemctl --user enable --now strix-battery.service`.
- The unit starts after `graphical-session.target`, stops with the session, and
  restarts on failure with a short delay.
- Missing console script or unusable `systemctl` produce one clear message and
  a distinct exit code.
- Tests cover the rendered unit, the path selection, and every failure branch.
  No test invokes the real `systemctl`.

## Non-goals

- A system-wide unit, root, or a udev rule (the README already documents the
  udev rule).
- Packaging for RPM, PyPI entry-point changes, or installing PyQt6.
- `--uninstall-service`: removal is two documented commands
  (`systemctl --user disable --now strix-battery`, `rm` the unit). One code
  path for now.
- An autostart `.desktop` file. It is the fallback for desktops without
  `graphical-session.target`; one README sentence explains it, no file ships.

## Constraints

- `ExecStart=` needs an absolute path; `~` expands only as `%h` inside a user
  unit, and the clone path is machine-specific, so the command resolves both
  paths at install time instead of shipping a template.
- The console script lives in `.venv/bin`. `uv run` puts that directory on
  `PATH`; a bare `.venv/bin/python main.py` does not. Resolution order:
  `shutil.which("strix-battery")`, then `Path(sys.executable).with_name(
  "strix-battery")`, then an error.
- Fedora 44 / systemd 259 supports `Type=exec`, `Restart=on-failure`,
  `RestartSec=3` and `TimeoutStopSec=5`.
- `WantedBy=graphical-session.target` requires a desktop that reaches the
  target. The README names `default.target` as the adjustment for others.
- SELinux enforcing: writing under the user's `~/.config` and running
  `systemctl --user` need no policy change.

## Approaches considered

1. **Autostart `.desktop`.** Simplest and DE-neutral, and on KDE it is turned
   into a generated unit anyway. But the generated unit has `Restart=no`, while
   the tray calls `exit(1)` when no StatusNotifierItem host is reachable yet, so
   a login race leaves no tray for the whole session. Its unit name
   (`app-strix\x2dbattery@autostart.service`) is also unfriendly to type.
2. **systemd user unit plus install command (chosen).** Restart on failure,
   readable unit name, journald logs, session-scoped lifetime, and the same
   install path the user asked for.
3. **Ship a unit file only.** Rejected: the clone path is machine-specific and
   a wrong `ExecStart` fails silently at login.

## How it works

- New flag `--install-service` in `main()`, handled before any device work: it
  needs no headset.
- `strix_battery/service.py` holds the logic: a pure
  `render_service_unit(exec_start)` and an installer that resolves the unit
  directory, writes the file, and calls `systemctl` through an injectable
  runner used by the tests.
- Unit body: `Description`, `PartOf=` / `After=graphical-session.target`,
  `Type=exec`, `ExecStart=<resolved> --tray`, `Restart=on-failure`,
  `RestartSec=3`, `TimeoutStopSec=5`, `WantedBy=graphical-session.target`.
- Exit codes: 0 success, new `EXIT_SERVICE_FAILED = 3` for install failures.
  The documented 0/1/2 meanings stay untouched.
- If `systemctl` fails, the unit file stays on disk and the message prints the
  two manual commands; deleting it would hide a half-done install.
- Output is three lines: unit path, "enabled and started", and the
  `journalctl --user -u strix-battery -f` hint.

## Verification

- Unit tests: rendered content, `XDG_CONFIG_HOME` override, both resolution
  branches, missing script, `systemctl` failure (file kept, exit 3), and no
  file written when resolution fails.
- Manual on this machine: install, `systemctl --user status`, quit from the
  tray menu, `systemctl --user start` again, check journald.
- Four gates green; version 1.3.0; `uv lock`.

## Left to the builder

- Exact helper names and whether the installer raises or returns the reason.
- Commit staging of the version bump, because the working tree already carries
  unrelated pending changes (`pillow>=13.0.0`, `device.py`, `uv.lock`).
