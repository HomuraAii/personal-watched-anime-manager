from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPixmap


@dataclass(frozen=True, slots=True)
class DetailPalette:
    background: QColor
    surface: QColor
    footer: QColor
    accent: QColor
    accent_soft: QColor
    text: QColor
    muted: QColor
    border: QColor


def default_detail_palette() -> DetailPalette:
    return DetailPalette(
        background=QColor("#edf3f0"),
        surface=QColor("#f8fbf9"),
        footer=QColor("#dfeae5"),
        accent=QColor("#24766d"),
        accent_soft=QColor("#d4e6e0"),
        text=QColor("#1d302d"),
        muted=QColor("#687b76"),
        border=QColor("#c8d9d3"),
    )


def palette_from_pixmap(pixmap: QPixmap | None) -> DetailPalette:
    if pixmap is None or pixmap.isNull():
        return default_detail_palette()

    image = pixmap.toImage().convertToFormat(QImage.Format.Format_RGB32)
    sample = image.scaled(
        32,
        32,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )
    sin_sum = 0.0
    cos_sum = 0.0
    saturation_sum = 0.0
    weight_sum = 0.0
    for y in range(sample.height()):
        for x in range(sample.width()):
            color = sample.pixelColor(x, y)
            hue, saturation, value, alpha = color.getHsvF()
            if alpha <= 0.0 or value < 0.12 or value > 0.96:
                continue
            weight = max(saturation, 0.08) * (1.0 - abs(value - 0.55) * 0.65)
            angle = 2.0 * math.pi * max(hue, 0.0)
            sin_sum += math.sin(angle) * weight
            cos_sum += math.cos(angle) * weight
            saturation_sum += saturation * weight
            weight_sum += weight

    if weight_sum <= 0.0:
        return default_detail_palette()

    hue = (math.atan2(sin_sum, cos_sum) % (2.0 * math.pi)) / (2.0 * math.pi)
    saturation = saturation_sum / weight_sum

    background = QColor.fromHslF(
        hue, _clamp(saturation * 0.68, 0.16, 0.40), 0.92
    )
    surface = QColor.fromHslF(
        hue, _clamp(saturation * 0.48, 0.10, 0.30), 0.965
    )
    footer = QColor.fromHslF(
        hue, _clamp(saturation * 0.60, 0.14, 0.36), 0.86
    )
    accent = QColor.fromHslF(
        hue, _clamp(saturation * 0.92, 0.42, 0.76), 0.32
    )
    accent_soft = QColor.fromHslF(
        hue, _clamp(saturation * 0.58, 0.18, 0.44), 0.83
    )
    text = QColor.fromHslF(hue, 0.24, 0.15)
    muted = QColor.fromHslF(hue, 0.20, 0.38)
    border = QColor.fromHslF(
        hue, _clamp(saturation * 0.35, 0.10, 0.25), 0.76
    )
    return DetailPalette(
        background=background,
        surface=surface,
        footer=footer,
        accent=accent,
        accent_soft=accent_soft,
        text=text,
        muted=muted,
        border=border,
    )


def detail_stylesheet(palette: DetailPalette) -> str:
    return f"""
        QDialog#detailDialog {{
            background: transparent;
        }}
        QFrame#detailCard {{
            background: {palette.background.name()};
            border: 0;
            border-radius: 22px;
        }}
        QScrollArea#detailScroll, QWidget#detailContent {{
            background: transparent;
            border: 0;
        }}
        QFrame#detailFooter {{
            background: {palette.footer.name()};
            border-top: 1px solid {palette.border.name()};
            border-bottom-left-radius: 22px;
            border-bottom-right-radius: 22px;
        }}
        QLabel#detailTitle {{
            color: {palette.text.name()};
            font-family: "Segoe UI Variable Display", "Microsoft YaHei UI", "Yu Gothic UI";
            font-size: 29px;
            font-weight: 700;
        }}
        QLabel#sectionTitle {{
            color: {palette.text.name()};
            font-family: "Segoe UI Variable Display", "Microsoft YaHei UI", "Yu Gothic UI";
            font-size: 15px;
            font-weight: 700;
        }}
        QLabel#mutedLabel {{
            color: {palette.muted.name()};
            font-size: 12px;
        }}
        QLabel#statusBadge {{
            color: #ffffff;
            background: {palette.accent.name()};
            border-radius: 12px;
            padding: 5px 11px;
            font-size: 12px;
            font-weight: 700;
        }}
        QLabel#softBadge {{
            color: {palette.text.name()};
            background: {palette.surface.name()};
            border: 1px solid {palette.border.name()};
            border-radius: 12px;
            padding: 4px 10px;
            font-size: 12px;
            font-weight: 600;
        }}
        QProgressBar {{
            background: rgba(255, 255, 255, 160);
            border: 0;
            border-radius: 4px;
            min-height: 7px;
            max-height: 7px;
        }}
        QProgressBar::chunk {{
            background: {palette.accent.name()};
            border-radius: 4px;
        }}
        QFrame#summaryPanel {{
            background: rgba(255, 255, 255, 135);
            border: 1px solid rgba(255, 255, 255, 190);
            border-radius: 16px;
        }}
        QLabel#summaryText {{
            color: {palette.text.name()};
            background: transparent;
            border: 0;
            font-family: "Segoe UI Variable Text", "Microsoft YaHei UI", "Yu Gothic UI";
            font-size: 14px;
            font-weight: 400;
        }}
        QLabel#tagChip {{
            background: rgba(255, 255, 255, 195);
            border: 1px solid {palette.border.name()};
            border-radius: 13px;
            padding: 4px 10px;
            font-size: 12px;
        }}
        QFrame#sectionDivider {{
            background: rgba(255, 255, 255, 130);
        }}
        QFrame#peopleRow {{
            background: rgba(255, 255, 255, 105);
            border: 1px solid rgba(255, 255, 255, 155);
            border-radius: 12px;
        }}
        QLabel#peopleRole {{
            color: {palette.muted.name()};
            font-size: 12px;
        }}
        QLabel#peopleName {{
            color: {palette.text.name()};
            font-size: 13px;
            font-weight: 600;
        }}
        QLabel#staffInfoLabel {{
            color: {palette.text.name()};
            font-size: 13px;
        }}
        QPushButton#secondaryButton {{
            color: {palette.text.name()};
            background: rgba(255, 255, 255, 185);
            border: 1px solid {palette.border.name()};
            border-radius: 10px;
        }}
        QPushButton#primaryButton {{
            color: #ffffff;
            background: {palette.accent.name()};
            border: 0;
            border-radius: 10px;
        }}
        QPushButton#primaryButton:hover {{
            background: {palette.accent.darker(112).name()};
        }}
    """


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(value, maximum))
