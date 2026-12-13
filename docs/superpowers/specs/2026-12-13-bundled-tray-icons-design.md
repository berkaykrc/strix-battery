# Bundled tray icons: remove Pillow

## Intent and why

Pillow is a runtime dependency, but its only production use is to draw the
tray icon in `strix_battery/icon.py`. The tray already requires PyQt6. If
we bundle the icon pictures in the package and load them with PyQt6, we
can remove Pillow from the dependency list.

The real percent values in the tray path are already steps, not 0-100:
`headset_level_from_voltage` in `strix_battery/device.py` returns only
10, 25, 50, 75, or 100. The disconnected state does not use a percent.
So a small fixed set of pictures covers every state the tray can show.
No rounding rule is needed in the icon code.

## Goals

- Bundle 11 still PNG pictures in the package: five discharging levels
  (10, 25, 50, 75, 100), five charging levels (10, 25, 50, 75, 100), and
  one disconnected picture.
- Keep the current look exactly: 128x128, same colours per level, same
  battery fill per level, bolt while charging, slash while disconnected.
- Load the matching picture at run time with PyQt6 `QPixmap`.
- Remove `pillow` from the runtime dependencies in `pyproject.toml` and
  refresh `uv.lock`.
- Update `strix_battery/tray.py`, the exports in
  `strix_battery/__init__.py`, and the tests.
- Make sure the PNG files are included when the package is built.

## Non-goals

- No change to the headset step table, the charging voltage lift, the
  display deadband, the low-battery notice, or any percent shown in menu
  text or tooltip.
- No new rounding or bucketing logic. The device code already gives the
  steps.
- No runtime drawing with QPainter, and no runtime use of Pillow.
- No new third-party dependency.

## Approaches considered

1. **Exact still pictures per percent (rejected).** One picture for every
   percent 0-100, charging and discharging. Correct look, but about 203
   files for values the tray never sends.
2. **Bundled still pictures at the headset steps (chosen).** Eleven PNG
   files, generated once from the current Pillow drawing code before the
   code is removed. Run time only loads a file: the smallest run-time
   code, the same look, and no Pillow.
3. **Draw with QPainter (rejected).** Qt API can draw the same picture at
   run time with no files and no Pillow. Rejected for this change because
   it means rewriting the drawing code for no benefit over still
   pictures.

## Design

- Generate the PNG files one time with the current
  `render_tray_icon` code. Save them under `strix_battery/icons/` with
  names that state the state, for example `disconnected.png`,
  `level-10.png`, `level-10-charging.png`, up to `level-100-charging.png`.
- Replace `render_tray_icon` and `pil_to_qpixmap` in
  `strix_battery/icon.py` with one function that takes the same state
  (percent step, charging, connected) and returns a `QPixmap` loaded
  from the matching bundled file. The percent must be one of the headset
  steps; the disconnected state selects the disconnected file.
- `strix_battery/tray.py` calls the new function and sets the returned
  pixmap as the tray icon. The rest of the tray code does not change.
- `pyproject.toml` drops `pillow` from `dependencies`, adds the icon
  files as package data, and `uv.lock` is refreshed. The version bump
  rides with the implementation change, once, per `AGENTS.md`.

## Constraints

- Existing tests are extended, not rewritten. New behaviour needs a
  failing test first.
- The tray tests drive PyQt6 through hand-built fakes, so the loader must
  keep the lazy in-function PyQt6 import pattern the tests rely on.
- All four gates in `AGENTS.md` must pass: unit tests, `ruff check`,
  `ruff format --check`, and `ty check`.

## Left to the builder

- The exact file names and the exact function name.
- How the loader finds the files in the package (for example
  `importlib.resources` or a path next to `icon.py`), in a way that also
  works from a built wheel.
- How the tests fake `QPixmap` file loading so each of the 11 states is
  asserted to select its own existing file.
- The version bump level (patch or minor) and its placement in the first
  implementation commit.
