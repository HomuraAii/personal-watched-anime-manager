from __future__ import annotations

import qtawesome as qta
from PySide6.QtGui import QIcon


def icon(name: str, color: str = "#243936") -> QIcon:
    return qta.icon(name, color=color)
