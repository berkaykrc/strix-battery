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
