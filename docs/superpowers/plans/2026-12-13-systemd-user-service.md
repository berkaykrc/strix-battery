# systemd user service install command Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `strix-battery --install-service`, which writes and enables a
systemd user unit that runs the tray with the desktop session.

**Architecture:** A new `strix_battery/service.py` holds a pure unit renderer and
the installer (path resolution, file write, `systemctl` calls behind an
injectable runner). `main()` gains one flag that calls the installer before any
device branch and maps failure to a new exit code 3.

**Tech Stack:** Python 3.12, `unittest` + `unittest.mock`, argparse, systemd
user units (Fedora 44, systemd 259).

**Spec:** `docs/superpowers/specs/2026-12-13-systemd-user-service-design.md`

## Global Constraints

- No new dependencies; runtime stays `pillow` + `pyqt6`, dev stays `ruff` + `ty`.
- All four gates must pass before a task is called done:
  `uv run python -m unittest discover -s tests`,
  `uv run --group dev ruff check .`,
  `uv run --group dev ruff format --check .`,
  `uv run --group dev ty check`.
- Tests live in `tests/test_main.py`; extend it, do not rewrite it.
- Version goes 1.2.0 → 1.3.0 exactly once, in Task 1's commit, with `uv lock`.
- Unit name is `strix-battery.service`; directory is
  `$XDG_CONFIG_HOME/systemd/user`, falling back to `~/.config/systemd/user`
  when `XDG_CONFIG_HOME` is unset **or empty**.
- Unit text must contain these lines exactly:
  `After=graphical-session.target`, `PartOf=graphical-session.target`,
  `Type=exec`, `Restart=on-failure`, `RestartSec=3`, `TimeoutStopSec=5`,
  `WantedBy=graphical-session.target`, and `<binary> --tray` in `ExecStart=`.
- Exit codes 0/1/2 keep their documented meanings; install failures add 3
  (`EXIT_SERVICE_FAILED`).
- The working tree is clean as of commit `abb34bc`; the only edit
  `pyproject.toml` gets is the version line.

## Review Focus

1. A clone path with a space in it (`/home/a b/hidapi`) — `ExecStart` must quote
   the binary so systemd does not split it into two arguments. Tested in Task 1.
2. Install run without `uv` on `PATH` (bare `.venv/bin/python main.py`) — the
   console script must still be found next to `sys.executable`. Tested in Task 2.
3. Re-running the install with the unit already on disk — it must overwrite and
   enable again, not fail. Tested in Task 2.
4. `systemctl` missing or no user manager (ssh without a session) — the file
   must stay, the message must name the manual commands, exit 3. Tested in
   Task 2 and Task 3.
5. `XDG_CONFIG_HOME` set to an empty string — must fall back to `~/.config`,
   never write a relative `systemd/user` directory. Tested in Task 1.

---

### Task 1: Unit text and unit path

**Files:**
- Create: `strix_battery/service.py`
- Modify: `tests/test_main.py` (new `ServiceUnitTests`; extend the module import)
- Modify: `pyproject.toml` (version only), `uv.lock`

**Interfaces:**
- Consumes: nothing.
- Produces: `SERVICE_NAME: str`, `service_unit_dir() -> pathlib.Path`,
  `render_service_unit(exec_start: str) -> str`.

- [ ] **Step 1: Write the failing tests**

Add to the module import in `tests/test_main.py`:
`from strix_battery import battery, device, icon, service, tray`

```python
class ServiceUnitTests(unittest.TestCase):
    """The unit text and its path are what a typo would break silently."""

    def test_the_unit_starts_the_tray_after_the_graphical_session(self):
        unit = service.render_service_unit("/opt/strix/.venv/bin/strix-battery")
        self.assertIn("After=graphical-session.target", unit)
        self.assertIn("PartOf=graphical-session.target", unit)
        self.assertIn("WantedBy=graphical-session.target", unit)
        self.assertIn("Type=exec", unit)
        self.assertIn("Restart=on-failure", unit)
        self.assertIn("RestartSec=3", unit)
        self.assertIn("TimeoutStopSec=5", unit)
        self.assertIn(
            "ExecStart=/opt/strix/.venv/bin/strix-battery --tray", unit
        )

    def test_a_path_with_a_space_is_quoted_so_systemd_keeps_it_whole(self):
        unit = service.render_service_unit("/home/a b/.venv/bin/strix-battery")
        self.assertIn(
            'ExecStart="/home/a b/.venv/bin/strix-battery" --tray', unit
        )

    def test_the_unit_lives_under_xdg_config_home(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, {"XDG_CONFIG_HOME": d}, clear=False),
        ):
            self.assertEqual(
                service.service_unit_dir(), pathlib.Path(d) / "systemd" / "user"
            )

    def test_an_empty_xdg_config_home_falls_back_to_dot_config(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, {"XDG_CONFIG_HOME": ""}, clear=False),
            patch(
                "strix_battery.service.pathlib.Path.home",
                return_value=pathlib.Path(d),
            ),
        ):
            self.assertEqual(
                service.service_unit_dir(),
                pathlib.Path(d) / ".config" / "systemd" / "user",
            )
```

- [ ] **Step 2: Run the tests and watch them fail**

Run: `uv run python -m unittest tests.test_main.ServiceUnitTests -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'strix_battery.service'`.

- [ ] **Step 3: Implement `strix_battery/service.py`**

```python
"""systemd user unit for the tray: render it, and install it.

The unit is generated at install time instead of shipped as a template: the
console script and the clone live at machine-specific paths, and a wrong
`ExecStart` fails only at the next login, with no output to read.
"""

import os
import pathlib

SERVICE_NAME = "strix-battery.service"


def service_unit_dir() -> pathlib.Path:
    config_home = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = pathlib.Path(config_home) if config_home else pathlib.Path.home() / ".config"
    return base / "systemd" / "user"
```

`render_service_unit` returns this text, with `{exec_start}` replaced and the
binary wrapped in double quotes when it contains a space:

```ini
[Unit]
Description=ASUS ROG Strix Go 2.4 battery tray
PartOf=graphical-session.target
After=graphical-session.target

[Service]
Type=exec
ExecStart={exec_start} --tray
Restart=on-failure
RestartSec=3
TimeoutStopSec=5

[Install]
WantedBy=graphical-session.target
```

- [ ] **Step 4: Run the tests and the gates**

Run: `uv run python -m unittest tests.test_main.ServiceUnitTests -v`
Expected: 4 passed.
Run: `uv run --group dev ruff check . && uv run --group dev ruff format --check . && uv run --group dev ty check`
Expected: clean.

- [ ] **Step 5: Bump the version and commit**

Set `version = "1.3.0"` in `pyproject.toml`, run `uv lock`, then:

```bash
git add pyproject.toml uv.lock strix_battery/service.py tests/test_main.py
git commit -m "feat: render a systemd user unit for the tray"
```

---

### Task 2: Console-script resolution and install

**Files:**
- Modify: `strix_battery/service.py`
- Modify: `tests/test_main.py` (new `ServiceInstallTests`)

**Interfaces:**
- Consumes: `SERVICE_NAME`, `service_unit_dir()`, `render_service_unit(exec_start)`.
- Produces:
  `class ServiceInstallError(RuntimeError)`;
  `resolve_tray_command(*, which=shutil.which, executable: str | None = None) -> str`;
  `install_service(*, unit_dir: pathlib.Path | None = None, which=shutil.which, runner=subprocess.run) -> pathlib.Path`.

- [ ] **Step 1: Write the failing tests**

```python
class ServiceInstallTests(unittest.TestCase):
    """An installer that reports the wrong thing strands the user at login."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        self.script = self.bin / "strix-battery"
        self.script.write_text("")
        self.unit_dir = self.dir / "unit"

    def runner(self, returncode=0):
        calls = []

        def run(cmd, **kwargs):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode, "", "boom")

        run.calls = calls
        return run

    def test_install_writes_the_unit_and_enables_it(self):
        run = self.runner()
        path = service.install_service(
            unit_dir=self.unit_dir, which=lambda name: str(self.script), runner=run
        )
        self.assertEqual(path, self.unit_dir / "strix-battery.service")
        self.assertIn(f"ExecStart={self.script} --tray", path.read_text())
        self.assertEqual(
            run.calls,
            [
                ["systemctl", "--user", "daemon-reload"],
                ["systemctl", "--user", "enable", "--now", "strix-battery.service"],
            ],
        )

    def test_an_existing_unit_is_overwritten(self):
        self.unit_dir.mkdir()
        stale = self.unit_dir / "strix-battery.service"
        stale.write_text("# stale")
        service.install_service(
            unit_dir=self.unit_dir,
            which=lambda name: str(self.script),
            runner=self.runner(),
        )
        self.assertIn("ExecStart=", stale.read_text())

    def test_a_script_missing_from_path_is_found_beside_the_interpreter(self):
        command = service.resolve_tray_command(
            which=lambda name: None, executable=str(self.bin / "python")
        )
        self.assertEqual(command, str(self.script))

    def test_a_missing_console_script_fails_without_writing_a_unit(self):
        with self.assertRaises(service.ServiceInstallError) as caught:
            service.install_service(
                unit_dir=self.unit_dir,
                which=lambda name: None,
                executable=str(self.bin / "python"),
                runner=self.runner(),
            )
        self.assertIn("uv sync", str(caught.exception))
        self.assertFalse(self.unit_dir.exists())

    def test_a_failed_systemctl_keeps_the_unit_and_names_the_manual_commands(self):
        with self.assertRaises(service.ServiceInstallError) as caught:
            service.install_service(
                unit_dir=self.unit_dir,
                which=lambda name: str(self.script),
                runner=self.runner(returncode=1),
            )
        self.assertTrue(self.unit_dir.joinpath("strix-battery.service").exists())
        self.assertIn(
            "systemctl --user enable --now strix-battery.service",
            str(caught.exception),
        )

    def test_a_missing_systemctl_is_reported_as_an_install_failure(self):
        def run(cmd, **kwargs):
            raise FileNotFoundError("systemctl")

        with self.assertRaises(service.ServiceInstallError) as caught:
            service.install_service(
                unit_dir=self.unit_dir,
                which=lambda name: str(self.script),
                runner=run,
            )
        self.assertIn("systemctl", str(caught.exception))
```

- [ ] **Step 2: Run the tests and watch them fail**

Run: `uv run python -m unittest tests.test_main.ServiceInstallTests -v`
Expected: FAIL, `AttributeError` / `ServiceInstallError` not defined.

- [ ] **Step 3: Implement resolution and install**

`resolve_tray_command` checks `which(SERVICE_NAME.removesuffix(".service"))`
first, then `pathlib.Path(executable or sys.executable).with_name("strix-battery")`;
it raises `ServiceInstallError` naming `uv sync` when neither exists.

`install_service` calls `resolve_tray_command`, creates the unit directory with
`mkdir(parents=True, exist_ok=True)`, writes `render_service_unit(command)`,
then runs the two `systemctl --user` commands with
`runner(cmd, check=False, capture_output=True, text=True)`. A non-zero return
code or `FileNotFoundError` raises `ServiceInstallError` whose text keeps the
written path, the reason, and these two lines:

```
  systemctl --user daemon-reload
  systemctl --user enable --now strix-battery.service
```

- [ ] **Step 4: Run the tests and the gates**

Run: `uv run python -m unittest tests.test_main.ServiceInstallTests -v`
Expected: 6 passed.
Run: `uv run python -m unittest discover -s tests`
Expected: 156 passed, OK.
Run the three dev gates; expected clean.

- [ ] **Step 5: Commit**

```bash
git add strix_battery/service.py tests/test_main.py
git commit -m "feat: install and enable the tray user service"
```

---

### Task 3: CLI flag, exports and documentation

**Files:**
- Modify: `strix_battery/__init__.py` (imports, `__all__`, exit code, flag)
- Modify: `tests/test_main.py` (new `ServiceCliTests`)
- Modify: `README.md`

**Interfaces:**
- Consumes: `install_service(...)`, `ServiceInstallError`.
- Produces: `EXIT_SERVICE_FAILED = 3`; `--install-service`; exports
  `ServiceInstallError`, `install_service`, `render_service_unit`,
  `resolve_tray_command`, `service_unit_dir` from `main` and `strix_battery`.

- [ ] **Step 1: Write the failing tests**

```python
class ServiceCliTests(unittest.TestCase):
    """`--install-service` is setup, not a device query; its failure has its own code."""

    def test_the_flag_installs_the_service_and_exits_zero(self):
        unit = pathlib.Path("/tmp/unit/strix-battery.service")
        with patch("strix_battery.install_service", return_value=unit):
            code, out, _ = run_cli(["--install-service"])
        self.assertEqual(code, 0)
        self.assertIn(str(unit), out)
        self.assertIn("journalctl --user -u strix-battery -f", out)

    def test_an_install_failure_exits_with_code_three(self):
        error = strix_battery.ServiceInstallError("run `uv sync` first")
        with patch("strix_battery.install_service", side_effect=error):
            code, out, _ = run_cli(["--install-service"])
        self.assertEqual(code, 3)
        self.assertIn("uv sync", out)
```

- [ ] **Step 2: Run the tests and watch them fail**

Run: `uv run python -m unittest tests.test_main.ServiceCliTests -v`
Expected: FAIL, the flag is rejected by argparse.

- [ ] **Step 3: Wire the flag**

In `strix_battery/__init__.py`: import the five names from `.service`, add them
to `__all__` in sorted order, add `EXIT_SERVICE_FAILED = 3` beside the other
exit codes, add the argparse flag
`--install-service` (`action="store_true"`, help "Install and enable a systemd
user service for the tray"), and branch before `--tray`:

```python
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
```

- [ ] **Step 4: Document it in `README.md`**

Add `uv run strix-battery --install-service` to the Usage list and a
`### Running as a systemd user service` section after Usage: what the command
writes, `systemctl --user status strix-battery`, `journalctl --user -u
strix-battery -f`, the removal pair (`disable --now`, `rm` the unit), the exit
code 3 sentence, and one sentence that desktops without
`graphical-session.target` should replace both target lines with
`default.target` or use an XDG autostart entry instead.

- [ ] **Step 5: Run the gates**

Run: `uv run python -m unittest discover -s tests`
Expected: 158 passed, OK.
Run: `uv run --group dev ruff check . && uv run --group dev ruff format --check . && uv run --group dev ty check`
Expected: clean.

- [ ] **Step 6: Commit**

```bash
git add strix_battery/__init__.py tests/test_main.py README.md
git commit -m "feat: add --install-service and document the unit"
```

---

## Manual verification (after all tasks)

Run on this machine, in a real KDE session:

```bash
uv run strix-battery --install-service
systemctl --user status strix-battery --no-pager
journalctl --user -u strix-battery -n 5 --no-pager
```

Expected: unit active, tray icon appears, the terminal is free. Quit from the
tray menu, then `systemctl --user start strix-battery` brings it back.
