from pathlib import Path

from .device import HEADSET_LEVEL_LOW, HEADSET_LEVEL_STEPS

_ICONS = Path(__file__).parent / "icons"
# Derived from the device step table so a step change cannot strand the
# tray with a ValueError for a level the device legitimately reports.
_LEVELS = tuple(
    sorted({HEADSET_LEVEL_LOW, *(level for _, _, level in HEADSET_LEVEL_STEPS)})
)


def _icon_path(percentage: int, charging: bool, connected: bool) -> Path:
    """Bundled picture for one headset step. The device code only ever
    reports the steps in `_LEVELS`, so anything else is a caller bug."""
    if not connected:
        path = _ICONS / "disconnected.png"
    elif percentage not in _LEVELS:
        raise ValueError(f"no tray icon for percent step {percentage}")
    else:
        suffix = "-charging" if charging else ""
        path = _ICONS / f"level-{percentage}{suffix}.png"
    # A step can enter `_LEVELS` before its PNG exists. Fail here instead
    # of handing Qt a missing path, which it reports as a null pixmap.
    if not path.is_file():
        raise FileNotFoundError(f"bundled tray icon is missing: {path}")
    return path


def tray_icon_pixmap(percentage: int, charging: bool, connected: bool):
    """Load the bundled tray picture for this state as a Qt QPixmap."""
    from PyQt6.QtGui import QPixmap

    path = _icon_path(percentage, charging, connected)
    pixmap = QPixmap(str(path))
    # QPixmap(path) does not raise for an unloadable file; it returns null.
    if pixmap.isNull():
        raise RuntimeError(f"could not load tray icon: {path}")
    return pixmap
