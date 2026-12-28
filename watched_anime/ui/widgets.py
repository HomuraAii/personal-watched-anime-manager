from __future__ import annotations

import hashlib
import html

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QEvent,
    QPoint,
    QPropertyAnimation,
    QRect,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QTextLayout,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from watched_anime.models import WorkListItem
from watched_anime.ui.image_loader import ImageLoader, resolve_image_source


class FlowLayout(QLayout):
    def __init__(
        self,
        parent: QWidget | None = None,
        margin: int = 0,
        horizontal_spacing: int = 18,
        vertical_spacing: int = 18,
    ) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._horizontal_spacing = horizontal_spacing
        self._vertical_spacing = vertical_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            if item.isEmpty():
                continue
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(
            margins.left() + margins.right(),
            margins.top() + margins.bottom(),
        )
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        effective = rect.adjusted(
            margins.left(), margins.top(), -margins.right(), -margins.bottom()
        )
        x = effective.x()
        y = effective.y()
        line_height = 0

        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint()
            next_x = x + hint.width() + self._horizontal_spacing
            if (
                next_x - self._horizontal_spacing > effective.right() + 1
                and line_height > 0
            ):
                x = effective.x()
                y += line_height + self._vertical_spacing
                next_x = x + hint.width() + self._horizontal_spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())

        return y + line_height - rect.y() + margins.bottom()


class FlowCanvas(QWidget):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        horizontal_spacing: int = 18,
        vertical_spacing: int = 18,
    ) -> None:
        super().__init__(parent)
        self.flow_layout = FlowLayout(
            self,
            horizontal_spacing=horizontal_spacing,
            vertical_spacing=vertical_spacing,
        )
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self.flow_layout.heightForWidth(width)

    def update_content_height(self, width: int | None = None) -> None:
        target_width = self.width() if width is None else width
        self.flow_layout.activate()
        needed = max(self.flow_layout.heightForWidth(target_width), 0)
        if self.flow_layout.count() and needed == 0:
            return
        if self.height() != needed:
            self.setFixedHeight(needed)
        else:
            self.updateGeometry()

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        self.update_content_height(event.size().width())


class PosterLabel(QWidget):
    clicked = Signal()

    _PALETTE = (
        ("#e7b45a", "#9e5e20"),
        ("#4e8f86", "#1d544f"),
        ("#d77b69", "#8d3f34"),
        ("#7292b4", "#355675"),
        ("#9a8bb5", "#56456f"),
        ("#86a86b", "#496833"),
    )

    def __init__(
        self,
        placeholder_text: str,
        parent: QWidget | None = None,
        *,
        cover: bool = True,
        clickable: bool = False,
    ) -> None:
        super().__init__(parent)
        self._pixmap = None
        self._placeholder_text = placeholder_text.strip() or "未"
        self._cover = cover
        self._clickable = clickable
        self._image_opacity = 1.0
        self._opacity_animation = QPropertyAnimation(
            self,
            b"imageOpacity",
            self,
        )
        self._opacity_animation.setDuration(240)
        self._opacity_animation.setEasingCurve(
            QEasingCurve.Type.OutCubic
        )
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def _get_image_opacity(self) -> float:
        return self._image_opacity

    def _set_image_opacity(self, value: float) -> None:
        self._image_opacity = max(0.0, min(float(value), 1.0))
        self.update()

    imageOpacity = Property(
        float,
        _get_image_opacity,
        _set_image_opacity,
    )

    def set_pixmap(self, pixmap: object | None) -> None:
        self._opacity_animation.stop()
        self._pixmap = pixmap
        if pixmap is not None and not pixmap.isNull():
            self._image_opacity = 0.0
            self._opacity_animation.setStartValue(0.0)
            self._opacity_animation.setEndValue(1.0)
            self.update()
            self._opacity_animation.start()
            return
        self._image_opacity = 1.0
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            self._clickable
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        path = QPainterPath()
        path.addRoundedRect(self.rect(), 12, 12)
        painter.setClipPath(path)

        if self._pixmap is not None and not self._pixmap.isNull():
            painter.fillRect(self.rect(), QColor("#273936"))
            painter.save()
            painter.setOpacity(self._image_opacity)
            if self._cover:
                self._draw_cover_pixmap(painter, self._pixmap)
            else:
                self._draw_fitted_pixmap(painter, self._pixmap)
            painter.restore()
            return

        self._paint_placeholder(painter)

    def _draw_cover_pixmap(
        self,
        painter: QPainter,
        pixmap: QPixmap,
    ) -> None:
        if pixmap.isNull() or self.width() <= 0 or self.height() <= 0:
            return
        scaled_size = pixmap.size().scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        )
        x = (self.width() - scaled_size.width()) // 2
        y = (self.height() - scaled_size.height()) // 2
        painter.drawPixmap(
            QRect(QPoint(x, y), scaled_size),
            pixmap,
        )

    def _draw_fitted_pixmap(
        self,
        painter: QPainter,
        pixmap: QPixmap,
    ) -> None:
        if pixmap.isNull() or self.width() <= 0 or self.height() <= 0:
            return
        scaled_size = pixmap.size().scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
        )
        x = (self.width() - scaled_size.width()) // 2
        y = (self.height() - scaled_size.height()) // 2
        painter.drawPixmap(
            QRect(QPoint(x, y), scaled_size),
            pixmap,
        )

    def _paint_placeholder(self, painter: QPainter) -> None:
        digest = hashlib.md5(
            self._placeholder_text.encode("utf-8"), usedforsecurity=False
        ).digest()
        start_hex, end_hex = self._PALETTE[digest[0] % len(self._PALETTE)]
        painter.fillRect(self.rect(), QColor(start_hex))
        painter.setPen(QPen(QColor(end_hex), 0))

        font = QFont(self.font())
        font.setPixelSize(max(min(self.width(), self.height()) // 3, 24))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(
            self.rect(),
            Qt.AlignmentFlag.AlignCenter,
            self._placeholder_text[:1].upper(),
        )


class MotionSnapshot(QWidget):
    def __init__(
        self,
        pixmap: QPixmap | None,
        radius: float,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._pixmap = pixmap
        self._radius = radius
        self.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        self._pixmap = pixmap
        self.update()

    def pixmap(self) -> QPixmap | None:
        return self._pixmap

    def paintEvent(self, event: object) -> None:
        if self._pixmap is None or self._pixmap.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        path = QPainterPath()
        radius = min(self._radius, self.width() / 2, self.height() / 2)
        path.addRoundedRect(self.rect(), radius, radius)
        painter.setClipPath(path)
        painter.drawPixmap(self.rect(), self._pixmap)


def enable_text_selection(root: QWidget) -> None:
    for label in root.findChildren(QLabel):
        label.setTextInteractionFlags(
            label.textInteractionFlags()
            | Qt.TextInteractionFlag.TextSelectableByMouse
        )


def safe_grab(widget: QWidget) -> QPixmap:
    effect = widget.graphicsEffect()
    was_enabled = effect is not None and effect.isEnabled()
    if was_enabled:
        effect.setEnabled(False)
    try:
        return widget.grab()
    finally:
        if was_enabled:
            effect.setEnabled(True)


def tag_chip_html(
    name: str,
    count: int,
    *,
    accent: str = "#205f8d",
    muted: str = "#7b8793",
) -> str:
    return (
        f'<span style="color:{accent};">{html.escape(name)}</span>'
        f'&nbsp;&nbsp;<span style="color:{muted};">{count}</span>'
    )


def spaced_text_html(text: str, line_height: int = 155) -> str:
    content = html.escape(text).replace("\n", "<br>")
    return f'<div style="line-height:{line_height}%;">{content}</div>'


class StyledComboBox(QComboBox):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("styledCombo")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(42)
        self._popup_open = False
        self._popup = _ComboPopup(self)
        self._popup.chosen.connect(self._choose_row)
        self._popup.hidden.connect(self._popup_closed)

    def enterEvent(self, event: object) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: object) -> None:
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event: object) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self.hasFocus() or self._popup_open
        hovered = self.underMouse()
        box = QRect(
            self.width() - 34,
            (self.height() - 26) // 2,
            26,
            26,
        )
        if active:
            background = QColor("#dceee9")
            arrow = QColor("#1f766d")
        elif hovered:
            background = QColor("#e7f0ed")
            arrow = QColor("#31534e")
        else:
            background = QColor("#eef3f0")
            arrow = QColor("#60736e")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(box, 8, 8)

        center_x = box.center().x()
        center_y = box.center().y()
        pen = QPen(arrow, 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawLine(center_x - 4, center_y - 2, center_x, center_y + 2)
        painter.drawLine(center_x, center_y + 2, center_x + 4, center_y - 2)

    def showPopup(self) -> None:
        self._popup.populate(self)
        global_pos = self.mapToGlobal(QPoint(0, 0))
        screen = QApplication.screenAt(
            self.mapToGlobal(self.rect().center())
        ) or QApplication.primaryScreen()
        available = screen.availableGeometry()
        width = max(self.width(), 180) + 20
        rows = min(max(self.count(), 1), 8)
        height = rows * 42 + 46
        x = global_pos.x() - 10
        y = global_pos.y() + self.height() - 4
        if y + height > available.bottom():
            y = global_pos.y() - height + 4
        self._popup.resize(width, height)
        self._popup.move(x, y)
        self._popup_open = True
        self._popup.show()
        self._popup.raise_()
        self._popup.list_widget.setFocus()
        self.update()

    def hidePopup(self) -> None:
        self._popup.hide()
        self._popup_closed()

    def _popup_closed(self) -> None:
        self._popup_open = False
        self.update()

    def _choose_row(self, row: int) -> None:
        self.setCurrentIndex(row)
        self.hidePopup()
        self.setFocus()

    def hideEvent(self, event: object) -> None:
        self.hidePopup()
        super().hideEvent(event)


class _ComboItemDelegate(QStyledItemDelegate):
    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: object
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        selected = bool(
            option.state & QStyle.StateFlag.State_Selected
        )
        hovered = bool(
            option.state & QStyle.StateFlag.State_MouseOver
        )
        row = option.rect.adjusted(4, 2, -4, -2)
        if selected or hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(
                QColor("#dfede9") if selected else QColor("#f1f5f3")
            )
            painter.drawRoundedRect(row, 9, 9)

        text_rect = row.adjusted(12, 0, -12, 0)
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if icon is not None and hasattr(icon, "pixmap"):
            pixmap = icon.pixmap(QSize(16, 16))
            painter.drawPixmap(
                text_rect.x(),
                row.center().y() - 8,
                pixmap,
            )
            text_rect.setLeft(text_rect.left() + 24)

        font = QFont(option.font)
        font.setPixelSize(14)
        font.setBold(selected)
        painter.setFont(font)
        painter.setPen(
            QColor("#185d54") if selected else QColor("#263a36")
        )
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            str(index.data(Qt.ItemDataRole.DisplayRole) or ""),
        )
        painter.restore()

    def sizeHint(
        self, option: QStyleOptionViewItem, index: object
    ) -> QSize:
        del option, index
        return QSize(120, 42)


class _ComboListWidget(QListWidget):
    accepted = Signal(int)
    cancelled = Signal()

    def keyPressEvent(self, event: object) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.accepted.emit(self.currentRow())
            return
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
            return
        super().keyPressEvent(event)


class _ComboPopup(QFrame):
    chosen = Signal(int)
    hidden = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setObjectName("comboPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(0)

        self.card = QFrame()
        self.card.setObjectName("comboPopupCard")
        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(15, 35, 31, 75))
        self.card.setGraphicsEffect(shadow)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(1, 1, 1, 1)
        card_layout.setSpacing(0)

        self.list_widget = _ComboListWidget()
        self.list_widget.setObjectName("comboPopupList")
        self.list_widget.setItemDelegate(_ComboItemDelegate(self.list_widget))
        self.list_widget.setFrameShape(QFrame.Shape.NoFrame)
        self.list_widget.setMouseTracking(True)
        self.list_widget.setUniformItemSizes(True)
        self.list_widget.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.list_widget.setVerticalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel
        )
        self.list_widget.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.list_widget.itemClicked.connect(
            lambda item: self._choose(self.list_widget.row(item))
        )
        self.list_widget.accepted.connect(self._choose)
        self.list_widget.cancelled.connect(self.hide)
        card_layout.addWidget(self.list_widget)
        outer.addWidget(self.card)

    def populate(self, combo: QComboBox) -> None:
        self.list_widget.clear()
        for index in range(combo.count()):
            self.list_widget.addItem(
                QListWidgetItem(
                    combo.itemIcon(index),
                    combo.itemText(index),
                )
            )
        self.list_widget.setCurrentRow(combo.currentIndex())

    def _choose(self, row: int) -> None:
        if row >= 0:
            self.chosen.emit(row)
        self.hide()

    def hideEvent(self, event: object) -> None:
        self.hidden.emit()
        super().hideEvent(event)


def tag_chip_label(
    name: str,
    count: int,
    *,
    accent: str = "#205f8d",
    muted: str = "#7b8793",
) -> QLabel:
    label = QLabel()
    label.setObjectName("tagChip")
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setText(
        tag_chip_html(
            name,
            count,
            accent=accent,
            muted=muted,
        )
    )
    label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    label.setSizePolicy(
        QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
    )
    return label


def two_line_title(text: str, font: QFont, width: int) -> str:
    normalized = " ".join(text.split())
    layout = QTextLayout(normalized, font)
    layout.beginLayout()
    lines: list[tuple[int, int]] = []
    while len(lines) < 2:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        lines.append((line.textStart(), line.textLength()))
    layout.endLayout()
    if not lines:
        return normalized
    if len(lines) == 1 and lines[0][1] >= len(normalized):
        return normalized
    first = normalized[lines[0][0] : lines[0][0] + lines[0][1]].rstrip()
    if len(lines) < 2:
        return first
    remaining = normalized[lines[1][0] :].strip()
    second = QFontMetrics(font).elidedText(
        remaining, Qt.TextElideMode.ElideRight, width
    )
    return f"{first}\n{second}"


class TagCloudWidget(QWidget):
    selection_changed = Signal()
    layout_changed = Signal()

    def __init__(
        self,
        tags: list[tuple[str, int]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tags: list[tuple[str, int]] = []
        self._names: set[str] = set()
        self._selected: dict[str, int] = {}
        self._visible: list[int] = []
        self._rects: list[tuple[int, QRect]] = []
        self._hovered = -1
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self._font = QFont(self.font())
        self._font.setPixelSize(12)
        self._name_widths: list[int] = []
        self._count_widths: list[int] = []
        self._chip_widths: list[int] = []
        self.replace_tags(tags, include_selected=False)

    def sizeHint(self) -> QSize:
        return QSize(240, max(self.height(), 28))

    def _append_tag(self, name: str, count: int) -> bool:
        name = name.strip()
        if not name or name in self._names:
            return False
        metrics = QFontMetrics(self._font)
        name_width = metrics.horizontalAdvance(name)
        count_width = metrics.horizontalAdvance(str(count))
        self._tags.append((name, int(count)))
        self._names.add(name)
        self._name_widths.append(name_width)
        self._count_widths.append(count_width)
        self._chip_widths.append(name_width + count_width + 31)
        return True

    def replace_tags(
        self,
        tags: list[tuple[str, int]],
        *,
        include_selected: bool = True,
    ) -> None:
        self._tags = []
        self._names = set()
        self._name_widths = []
        self._count_widths = []
        self._chip_widths = []
        if include_selected:
            for name, count in self._selected.items():
                self._append_tag(name, count)
        for name, count in tags:
            self._append_tag(name, count)
        self._visible = list(range(len(self._tags)))
        self._hovered = -1
        self._recalculate_layout(self.width())
        self.update()

    def append_tags(self, tags: list[tuple[str, int]]) -> None:
        changed = False
        for name, count in tags:
            changed = self._append_tag(name, count) or changed
        if not changed:
            return
        self._visible = list(range(len(self._tags)))
        self._recalculate_layout(self.width())
        self.update()

    def _recalculate_layout(self, width: int) -> None:
        usable_width = max(width, 80)
        x = 10
        y = 10
        rects: list[tuple[int, QRect]] = []
        for index in self._visible:
            chip_width = self._chip_widths[index]
            if x > 10 and x + chip_width > usable_width - 10:
                x = 10
                y += 36
            rects.append((index, QRect(x, y, chip_width, 28)))
            x += chip_width + 8
        content_height = y + 38 if self._visible else 0
        self._rects = rects
        if self.height() != content_height:
            self.setFixedHeight(content_height)
            self.layout_changed.emit()
        self.updateGeometry()

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        self._recalculate_layout(event.size().width())

    def _index_at(self, point: QPoint) -> int:
        for index, rect in self._rects:
            if rect.contains(point):
                return index
        return -1

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        hovered = self._index_at(event.position().toPoint())
        if hovered != self._hovered:
            old_rect = (
                self._rect_for_index(self._hovered)
                if self._hovered >= 0
                else QRect()
            )
            self._hovered = hovered
            new_rect = (
                self._rect_for_index(hovered) if hovered >= 0 else QRect()
            )
            self.update(old_rect.united(new_rect))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: object) -> None:
        if self._hovered >= 0:
            old_rect = self._rect_for_index(self._hovered)
            self._hovered = -1
            self.update(old_rect)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            index = self._index_at(event.position().toPoint())
            if index >= 0:
                name, count = self._tags[index]
                if name in self._selected:
                    del self._selected[name]
                else:
                    self._selected[name] = count
                self.update(self._rect_for_index(index))
                self.selection_changed.emit()
        super().mouseReleaseEvent(event)

    def _rect_for_index(self, index: int) -> QRect:
        for rect_index, rect in self._rects:
            if rect_index == index:
                return rect
        return QRect()

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(self._font)
        metrics = QFontMetrics(self._font)
        exposed = event.rect()
        for index, chip_rect in self._rects:
            if not chip_rect.intersects(exposed):
                continue
            name, count = self._tags[index]
            if name in self._selected:
                background = QColor("#edf4fb")
                border = QColor("#3679a6")
                name_color = QColor("#185e91")
            elif index == self._hovered:
                background = QColor("#f6f9fc")
                border = QColor("#91b0ca")
                name_color = QColor("#205f8d")
            else:
                background = QColor("#ffffff")
                border = QColor("#bdcad7")
                name_color = QColor("#205f8d")

            paint_rect = chip_rect.adjusted(1, 1, -1, -1)
            painter.setBrush(background)
            painter.setPen(QPen(border, 1.3))
            painter.drawRoundedRect(
                paint_rect,
                paint_rect.height() / 2,
                paint_rect.height() / 2,
            )
            baseline = (
                chip_rect.y()
                + (chip_rect.height() + metrics.ascent() - metrics.descent()) // 2
            )
            x = chip_rect.x() + 12
            painter.setPen(name_color)
            painter.drawText(x, baseline, name)
            x += self._name_widths[index] + 7
            painter.setPen(QColor("#7b8793"))
            painter.drawText(x, baseline, str(count))

    def selected_names(self) -> list[str]:
        return list(self._selected)

    def set_checked_names(self, tags: list[tuple[str, int]]) -> None:
        self._selected = {
            name.strip(): int(count)
            for name, count in tags
            if name.strip()
        }
        current = list(self._tags)
        self.replace_tags(current, include_selected=True)
        self.selection_changed.emit()

    def has_tag(self, name: str) -> bool:
        return name in self._names

    def select_tag(self, name: str, count: int = 0) -> None:
        name = name.strip()
        if not name:
            return
        self._selected[name] = int(count)
        if name not in self._names:
            self._append_tag(name, count)
            self._visible = list(range(len(self._tags)))
        self._recalculate_layout(self.width())
        self.update()
        self.selection_changed.emit()

    def add_new_tag(self, name: str) -> None:
        if self._append_tag(name, 0):
            self._selected[name.strip()] = 0
            self._visible = list(range(len(self._tags)))
            self._recalculate_layout(self.width())
            self.update()
            self.selection_changed.emit()


class ClickableLabel(QLabel):
    clicked = Signal()

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._press_position: QPoint | None = None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._press_position = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        moved = (
            self._press_position is None
            or (
                event.position().toPoint() - self._press_position
            ).manhattanLength()
        )
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
            and moved <= 4
            and not self.hasSelectedText()
        ):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class BusySpinner(QWidget):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        color: str = "#ffffff",
        size: int = 24,
    ) -> None:
        super().__init__(parent)
        self._color = QColor(color)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._advance)
        self.setFixedSize(size, size)
        self.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )

    def start(self) -> None:
        self.show()
        self.raise_()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def _advance(self) -> None:
        self._angle = (self._angle + 24) % 360
        self.update()

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(3, 3, -3, -3)
        track = QColor(self._color)
        track.setAlpha(65)
        track_pen = QPen(track, 2.5)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.drawEllipse(rect)
        arc_pen = QPen(self._color, 2.5)
        arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(arc_pen)
        painter.drawArc(rect, -self._angle * 16, 270 * 16)


class AnimeCard(QFrame):
    increment_requested = Signal("qint64")
    complete_requested = Signal("qint64")
    detail_requested = Signal("qint64")
    image_requested = Signal("qint64", str, str)

    CARD_WIDTH = 232
    CARD_HEIGHT = 444
    POSTER_WIDTH = 230
    POSTER_HEIGHT = 324

    def __init__(
        self,
        item: WorkListItem,
        image_loader: ImageLoader,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.item = item
        self.image_loader = image_loader
        self.setObjectName("animeCard")
        self.setFixedSize(self.CARD_WIDTH, self.CARD_HEIGHT)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(22)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(20, 42, 38, 28))
        self.setGraphicsEffect(shadow)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 10)
        layout.setSpacing(0)

        self.poster = PosterLabel(
            item.display_title, self, cover=True, clickable=True
        )
        self.poster.setFixedSize(self.POSTER_WIDTH, self.POSTER_HEIGHT)
        self.poster.clicked.connect(self._open_image)
        layout.addWidget(self.poster)

        self.completing_overlay = QFrame(self.poster)
        self.completing_overlay.setObjectName("cardBusyOverlay")
        self.completing_overlay.setFixedSize(44, 44)
        self.completing_overlay.move(
            (self.POSTER_WIDTH - 44) // 2,
            (self.POSTER_HEIGHT - 44) // 2,
        )
        self.completing_overlay.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        self.completing_spinner = BusySpinner(
            self.completing_overlay, size=24
        )
        self.completing_spinner.move(10, 10)
        self.completing_spinner.hide()
        self.completing_overlay.hide()
        self._completing = False
        self._can_increment = item.watched_status_code > 0

        self.increment_button = QPushButton("+1", self.poster)
        self.increment_button.setObjectName("incrementButton")
        self.increment_button.setFixedSize(45, 32)
        self.increment_button.move(
            self.POSTER_WIDTH - 53, self.POSTER_HEIGHT - 42
        )
        self.increment_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.increment_button.hide()
        self.increment_button.clicked.connect(
            lambda: self.increment_requested.emit(self.item.subject_id)
        )
        completed = (
            item.total_episodes >= 0 and item.ep_status >= item.total_episodes
        )
        if completed:
            self.increment_button.setEnabled(False)

        body = QVBoxLayout()
        body.setContentsMargins(13, 11, 13, 0)
        body.setSpacing(6)

        title_font = QFont(self.font())
        title_font.setPixelSize(14)
        title_font.setBold(True)
        self.title_label = ClickableLabel()
        self.title_label.setTextFormat(Qt.TextFormat.RichText)
        self.title_label.setText(
            spaced_text_html(
                two_line_title(item.display_title, title_font, 204),
                130,
            )
        )
        self.title_label.setFont(title_font)
        self.title_label.setObjectName("cardTitle")
        self.title_label.setWordWrap(True)
        self.title_label.setFixedHeight(42)
        self.title_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        )
        self.title_label.clicked.connect(
            lambda: self.detail_requested.emit(self.item.subject_id)
        )
        body.addWidget(self.title_label)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(4)
        if item.watched_status_code <= 0:
            episode_text = "当季新番"
        else:
            episode_text = (
                f"已完成 {max(item.ep_status, 0)} / {item.total_episodes}"
                if item.ep_status >= 0
                else "尚未记录进度"
            )
        if item.ep_status >= 0 and item.total_episodes < 0:
            episode_text = f"已完成 {item.ep_status} / 未知"
        meta = QLabel(episode_text)
        meta.setObjectName("cardMeta")
        meta.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        meta_row.addWidget(meta)
        meta_row.addStretch()
        show_complete_button = (
            item.watched_status_code == 3
            and item.total_episodes > 0
            and item.ep_status == item.total_episodes
        )
        self.complete_button = QPushButton("看过", self)
        self.complete_button.setObjectName("cardCompleteButton")
        self.complete_button.setFixedSize(52, 26)
        self.complete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.complete_button.clicked.connect(
            lambda: self.complete_requested.emit(self.item.subject_id)
        )
        meta_row.addWidget(self.complete_button)
        self.complete_button.setVisible(show_complete_button)
        body.addLayout(meta_row)

        progress = QProgressBar()
        progress.setTextVisible(False)
        progress.setRange(0, max(item.total_episodes, 1))
        progress.setValue(
            min(max(item.ep_status, 0), max(item.total_episodes, 1))
            if item.total_episodes > 0
            else 0
        )
        body.addWidget(progress)
        layout.addLayout(body)

        image_loader.load(
            resolve_image_source(item.image_url, item.image_url_local),
            QSize(self.POSTER_WIDTH * 2, self.POSTER_HEIGHT * 2),
            self._set_image,
            cover=True,
        )
        self.installEventFilter(self)
        for child in self.findChildren(QWidget):
            child.installEventFilter(self)

    def _set_image(self, pixmap: object | None) -> None:
        self.poster.set_pixmap(pixmap)

    def _open_image(self) -> None:
        self.image_requested.emit(
            self.item.subject_id,
            resolve_image_source(self.item.image_url, self.item.image_url_local),
            self.item.display_title,
        )

    def set_completing(self, completing: bool) -> None:
        self._completing = completing
        self.complete_button.setText("" if completing else "看过")
        self.complete_button.setEnabled(not completing)
        self.complete_button.setCursor(
            Qt.CursorShape.BusyCursor
            if completing
            else Qt.CursorShape.PointingHandCursor
        )
        if completing:
            self.completing_overlay.show()
            self.completing_overlay.raise_()
            self.completing_spinner.start()
            return
        self.completing_spinner.stop()
        self.completing_overlay.hide()

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Enter, QEvent.Type.Leave):
            QTimer.singleShot(0, self._sync_hover)
        return super().eventFilter(watched, event)

    def _sync_hover(self) -> None:
        try:
            local = self.mapFromGlobal(QCursor.pos())
        except RuntimeError:
            return
        inside = self.rect().contains(local)
        self.increment_button.setVisible(self._can_increment and inside)
        if self._can_increment and inside:
            self.increment_button.raise_()
