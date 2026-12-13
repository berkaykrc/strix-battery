# Bundled Tray Icons Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace Pillow-drawn tray icons with 11 bundled PNG files loaded by PyQt6, and remove the Pillow runtime dependency.

**Architecture:** Generate the PNG files once from the current Pillow code in `strix_battery/icon.py`, store them in `strix_battery/icons/`, then replace the drawing code with a loader that maps the existing headset step, charging flag, and connected flag to a file path and returns `QPixmap(str(path))`. The tray, the package exports, and the dependency list follow from that one new function.

**Tech Stack:** Python 3.12, PyQt6 (`QPixmap`, lazy import inside the function, as today), setuptools package data, `unittest` + `unittest.mock`, `uv`.

**Spec:** `docs/superpowers/specs/2026-12-13-bundled-tray-icons-design.md`

## Global Constraints

- Percent values in the tray path are only the headset steps 10, 25, 50, 75, 100 from `headset_level_from_voltage` (`strix_battery/device.py:59-65`, `168-191`). No new rounding or bucketing logic.
- No change to the headset step table, charging voltage lift, display deadband, low-battery notice, menu text, or tooltip text.
- No new third-party dependency. Pillow leaves `pyproject.toml` `dependencies`; `uv.lock` is refreshed in the same change.
- Icon files are 128x128 RGBA PNGs with the current look: level 10 red, 25 orange, 50/75/100 green, charging cyan with bolt, disconnected grey with red slash.
- Existing tests are extended, not rewritten. New behaviour gets a failing test first (`AGENTS.md`).
- Version bump once for the whole plan, in the first implementation commit (Task 1), per `AGENTS.md`: patch `1.3.0` -> `1.3.1` (no user-visible behaviour change; dependency removal only). Later commits touch no version line.
- All four gates pass before the change is called done: `uv run python -m unittest discover -s tests`, `uv run --group dev ruff check .`, `uv run --group dev ruff format --check .`, `uv run --group dev ty check`.
- PyQt6 imports stay lazy (inside the function) so `install_fake_pyqt6` in `tests/test_main.py` keeps working.

## Review Focus

- Unsupported connected percent (for example 62 from a future caller): `_icon_path` raises `ValueError` instead of silently showing a wrong-level picture. Pinned in Task 2.
- Disconnected state: any percent/charging input selects `disconnected.png` (the tray passes `0, False` at `strix_battery/tray.py:151`). Pinned in Task 2.
- Missing icon file in a built wheel: tray shows a blank icon. Pinned by the wheel-content check in Task 3.
- `QPixmap` receives a `Path` object instead of a string: real Qt accepts a file name string; the loader passes `str(path)`. The permissive test fake accepts anything, so this is pinned by construction in Task 2, not by a fake.
- Generation-machine fonts: pictures are fixed at generation time, so run-time machines need no font. Pinned by the distinct-hash check in Task 1 (a missing bold font changes the text rendering but still produces distinct files; hashes prove the 11 states differ).

## File Structure

- Create: `strix_battery/icons/disconnected.png`, `level-10.png`, `level-25.png`, `level-50.png`, `level-75.png`, `level-100.png`, and the same five levels with `-charging.png` (11 files). Responsibility: the fixed tray pictures.
- Modify: `strix_battery/icon.py` (whole file). Responsibility: map state to a bundled file and load it as `QPixmap`. The Pillow drawing code and `pil_to_qpixmap` are deleted.
- Modify: `strix_battery/tray.py:6`, `17-21`, `141-154`. Responsibility: import and call the new loader; the missing-PyQt6 hint no longer mentions Pillow.
- Modify: `strix_battery/__init__.py:66`, `153-157`. Responsibility: public surface. `pil_to_qpixmap` and `render_tray_icon` leave `__all__`; `tray_icon_pixmap` enters. The star re-exports in `strix_battery/cli.py` and `main.py` follow automatically.
- Modify: `pyproject.toml:3`, `7-10`, plus package-data table. Responsibility: version bump, Pillow removal, icon files in the built package.
- Modify: `uv.lock`. Responsibility: refreshed by `uv lock` after the dependency change.
- Modify: `tests/test_main.py:122-123`, `512-513`, `1524-1531`, `2338-2339`, plus a new test class. Responsibility: pin the new surface and the state-to-file mapping.

---

### Task 1: Generate the bundled PNG icon files

**Files:**
- Create: `strix_battery/icons/*.png` (11 files listed above)
- Modify: `pyproject.toml:3` (version only, per Global Constraints)

**Interfaces:**
- Consumes: current `render_tray_icon(percentage: int, charging: bool, connected: bool)` in `strix_battery/icon.py:4-96`, still present in this task.
- Produces: the 11 PNG files Task 2 maps to. File names are fixed by this plan.

- [ ] **Step 1: Write the generation script in a clean scratch directory**

Create `/tmp/opencode-scratch/clean-run/generate_icons.py` (not in the repo):

```python
from pathlib import Path

from strix_battery.icon import render_tray_icon

out = Path("strix_battery/icons")
out.mkdir(parents=True, exist_ok=True)
for level in (10, 25, 50, 75, 100):
    render_tray_icon(level, False, True).save(out / f"level-{level}.png")
    render_tray_icon(level, True, True).save(out / f"level-{level}-charging.png")
render_tray_icon(0, False, False).save(out / "disconnected.png")
print("wrote", len(list(out.glob("*.png"))), "icons")
```

- [ ] **Step 2: Run it and verify the files**

Run: `uv run python /tmp/opencode-scratch/clean-run/generate_icons.py`
Expected: prints `wrote 11 icons`. Then:

Run: `uv run python -c "import hashlib,pathlib; fs=sorted(pathlib.Path('strix_battery/icons').glob('*.png')); print(len(fs)); print(len({hashlib.sha256(f.read_bytes()).hexdigest() for f in fs}))"`
Expected: `11` files and `11` distinct hashes (a level-10 charge/discharge pair differs by the bolt; disconnected differs from all).

- [ ] **Step 3: Commit assets and the version bump**

Edit `pyproject.toml:3`: `version = "1.3.0"` -> `version = "1.3.1"`. No other line of `pyproject.toml` changes in this task.

```bash
git add strix_battery/icons pyproject.toml
git commit -m "feat: bundle tray icon images at headset steps"
```

### Task 2: Loader function, tray wiring, and public surface

**Files:**
- Modify: `strix_battery/icon.py` (replace whole file)
- Modify: `strix_battery/tray.py:6`, `17-21`, `141-154`
- Modify: `strix_battery/__init__.py:66`, `153-157`
- Test: `tests/test_main.py` (new class `BundledTrayIconTests`; surface lists at lines 122-123 and 2338-2339; identity assertions at 1527-1531; stale comment at 512-513)

**Interfaces:**
- Consumes: the 11 files from Task 1; `HEADSET_LEVEL_STEPS` values 10/25/50/75/100 are the only connected percents.
- Produces: `tray_icon_pixmap(percentage: int, charging: bool, connected: bool) -> QPixmap` in `strix_battery/icon.py`, and the pure helper `_icon_path(percentage: int, charging: bool, connected: bool) -> pathlib.Path` in the same module. `tray.py` and `__init__.py` use `tray_icon_pixmap` only.

- [ ] **Step 1: Write the failing tests**

Add a new class after `TrayLayerTests` and update the three surface sites in the same edit round:

```python
class BundledTrayIconTests(unittest.TestCase):
    """The tray icon comes from bundled files, one per headset step."""

    def test_each_step_and_charging_state_maps_to_its_own_file(self):
        for level in (10, 25, 50, 75, 100):
            for charging in (False, True):
                with self.subTest(level=level, charging=charging):
                    path = icon._icon_path(level, charging, True)
                    self.assertTrue(path.is_file(), path)
                    suffix = "-charging" if charging else ""
                    self.assertEqual(path.name, f"level-{level}{suffix}.png")

    def test_disconnected_maps_to_the_disconnected_file(self):
        path = icon._icon_path(0, False, False)
        self.assertEqual(path.name, "disconnected.png")
        self.assertTrue(path.is_file(), path)

    def test_an_unsupported_connected_percent_is_rejected(self):
        with self.assertRaises(ValueError):
            icon._icon_path(62, False, True)
```

Surface edits in `tests/test_main.py`: replace `"pil_to_qpixmap"` and `"render_tray_icon"` with `"tray_icon_pixmap"` in both name lists (lines 122-123, 2338-2339); in `TrayLayerTests.test_the_tray_lives_in_its_own_modules` replace the two `assertIs` lines with `self.assertIs(main.tray_icon_pixmap, icon.tray_icon_pixmap)`; delete the stale `pil_to_qpixmap` comment at lines 512-513 (the `_PermissiveType` docstring keeps its general point: rewrite it to name class-level attribute access without the Pillow example).

Check the imports at the top of `tests/test_main.py` already bind `icon` and `main` (they do, per line 1530 usage); add nothing.

- [ ] **Step 2: Run the new tests to verify they fail**

Run: `uv run python -m unittest tests.test_main.BundledTrayIconTests -v`
Expected: FAIL with `AttributeError: module 'strix_battery.icon' has no attribute '_icon_path'` (and the surface tests fail on the old names). This is the correct failure: the loader does not exist yet.

- [ ] **Step 3: Implement the loader in `strix_battery/icon.py`**

Replace the whole file with:

```python
from pathlib import Path

_ICONS = Path(__file__).parent / "icons"
_LEVELS = (10, 25, 50, 75, 100)


def _icon_path(percentage: int, charging: bool, connected: bool) -> Path:
    """Bundled picture for one headset step. The device code only ever
    reports the steps in `_LEVELS`, so anything else is a caller bug."""
    if not connected:
        return _ICONS / "disconnected.png"
    if percentage not in _LEVELS:
        raise ValueError(f"no tray icon for percent step {percentage}")
    suffix = "-charging" if charging else ""
    return _ICONS / f"level-{percentage}{suffix}.png"


def tray_icon_pixmap(percentage: int, charging: bool, connected: bool):
    """Load the bundled tray picture for this state as a Qt QPixmap."""
    from PyQt6.QtGui import QPixmap

    return QPixmap(str(_icon_path(percentage, charging, connected)))
```

Keep the module docstring-free style of the current file (no new module docstring; the `_icon_path` docstring explains why an unsupported step is an error).

- [ ] **Step 4: Wire the tray and the public surface**

In `strix_battery/tray.py`: change line 6 to `from .icon import tray_icon_pixmap`; in `PYQT6_MISSING_HINT` (line 20) change `"  uv add PyQt6 pillow\n"` to `"  uv add PyQt6\n"`; in `update_state` replace `icon_img = render_tray_icon(pct, chg, connected=True)` and `icon_img = render_tray_icon(0, False, connected=False)` with `qpix = tray_icon_pixmap(pct, chg, connected=True)` / `qpix = tray_icon_pixmap(0, False, connected=False)`, and delete the separate `qpix = pil_to_qpixmap(icon_img)` line so `tray.setIcon(QIcon(qpix))` uses the loader result directly.

In `strix_battery/__init__.py`: change line 66 to `from .icon import tray_icon_pixmap`; in `__all__` delete `"pil_to_qpixmap"` (line 153) and `"render_tray_icon"` (line 157), and add `"tray_icon_pixmap"` after `"start_tray"` keeping the case-insensitive alphabetical order the list uses.

- [ ] **Step 5: Run the full test suite and the linters**

Run: `uv run python -m unittest discover -s tests`
Expected: PASS (all tests, including the permissive tray tests that drive `update_state` with the fake `QPixmap`).

Run: `uv run --group dev ruff check .` and `uv run --group dev ruff format --check .`
Expected: clean. If the format check flags the touched files, run `uv run --group dev ruff format` on those files only, then re-run the tests.

- [ ] **Step 6: Commit**

```bash
git add strix_battery/icon.py strix_battery/tray.py strix_battery/__init__.py tests/test_main.py
git commit -m "feat: load tray icons from bundled images"
```

### Task 3: Drop Pillow, ship the PNGs, and run all gates

**Files:**
- Modify: `pyproject.toml:7-10` and add `[tool.setuptools.package-data]`
- Modify: `uv.lock`
- Test: `tests/test_main.py` (no new test; the existing suite plus the build check below)

**Interfaces:**
- Consumes: `tray_icon_pixmap` and `_icon_path` from Task 2; the 11 PNG files from Task 1.
- Produces: a built wheel/sdist that contains `strix_battery/icons/*.png`, and a dependency list without Pillow.

- [ ] **Step 1: Remove Pillow and declare package data in `pyproject.toml`**

Delete the `"pillow>=13.0.0",` line from `dependencies` (line 8), leaving only PyQt6. After the `[tool.setuptools]` table (lines 25-28) add:

```toml
[tool.setuptools.package-data]
strix_battery = ["icons/*.png"]
```

No version line changes in this task (the bump landed in Task 1).

- [ ] **Step 2: Refresh the lock file**

Run: `uv lock`
Expected: `pillow` disappears from `uv.lock`; no other dependency changes.

- [ ] **Step 3: Verify no Pillow use remains and the package builds with the icons**

Run: `grep -rn "PIL\|pillow" strix_battery/ pyproject.toml`
Expected: no matches in `strix_battery/` or `pyproject.toml` (`docs/` mentions do not matter; Ruff excludes them too).

Run: `uv build`
Expected: `dist/strix_battery-1.3.1-*.whl` and sdist are produced. Then:

Run: `uv run python -c "import zipfile,glob; names=zipfile.ZipFile(glob.glob('dist/*.whl')[0]).namelist(); icons=[n for n in names if n.endswith('.png')]; print(len(icons)); assert len(icons)==11, icons"`
Expected: prints `11`. If the count is not 11, the package-data table is wrong; fix it before continuing. Remove the `dist/` artifacts after the check (`rm -rf dist`) unless the repo keeps them.

- [ ] **Step 4: Run all four gates**

Run: `uv run python -m unittest discover -s tests`
Run: `uv run --group dev ruff check .`
Run: `uv run --group dev ruff format --check .`
Run: `uv run --group dev ty check`
Expected: all green, no warnings, no errors.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml uv.lock
git commit -m "chore: drop pillow dependency"
```

---
