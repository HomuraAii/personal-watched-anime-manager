from __future__ import annotations

import logging
import re

from PySide6.QtCore import (
    Property,
    QByteArray,
    QEasingCurve,
    QEvent,
    QLocale,
    QPoint,
    QPropertyAnimation,
    QRect,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QDoubleValidator, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from watched_anime.bgm_subject import (
    BgmSubjectData,
    parse_staff_infobox,
    staff_infobox_json_from_text,
    staff_infobox_text,
)
from watched_anime.constants import (
    SUBJECT_TYPES,
    WATCHED_STATUSES,
    subject_type_label,
    watched_status_label,
)
from watched_anime.models import TagItem, WorkDetail, display_work_title
from watched_anime.repository import WatchedRepository, WorkInput
from watched_anime.ui.bgm_subject_loader import BgmSubjectAsyncLoader
from watched_anime.ui.color_theme import (
    DetailPalette,
    default_detail_palette,
    detail_stylesheet,
    palette_from_pixmap,
)
from watched_anime.ui.dialog_behavior import OutsideClickCloseMixin
from watched_anime.ui.feedback_dialogs import (
    TagNameDialog,
    ask_confirmation,
    show_message,
)
from watched_anime.ui.icons import icon
from watched_anime.ui.image_loader import ImageLoader, resolve_image_source
from watched_anime.ui.image_localizer import ImageLocalizer
from watched_anime.ui.widgets import (
    FlowCanvas,
    MotionSnapshot,
    PosterLabel,
    StyledComboBox,
    TagCloudWidget,
    enable_text_selection,
    safe_grab,
    spaced_text_html,
    tag_chip_html,
    tag_chip_label,
)


logger = logging.getLogger(__name__)


def _available_overlay_geometry(parent: QWidget | None) -> QRect:
    screen = (
        parent.window().screen()
        if parent is not None and parent.window().screen() is not None
        else QApplication.primaryScreen()
    )
    return screen.availableGeometry()


def _field_box(label_text: str, widget: QWidget) -> QWidget:
    container = QWidget()
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(5)
    label = QLabel(label_text)
    label.setProperty("formLabel", True)
    layout.addWidget(label)
    layout.addWidget(widget)
    return container


def _divider() -> QFrame:
    line = QFrame()
    line.setObjectName("sectionDivider")
    return line


def _unknown_spin(maximum: int = 100000) -> QSpinBox:
    spin = QSpinBox()
    spin.setRange(-1, maximum)
    spin.setSpecialValueText("未知")
    spin.setValue(-1)
    return spin


def _optional_rating_edit() -> QLineEdit:
    edit = QLineEdit()
    edit.setPlaceholderText("可留空")
    validator = QDoubleValidator(0.0, 100.0, 2, edit)
    validator.setNotation(QDoubleValidator.Notation.StandardNotation)
    validator.setLocale(QLocale.c())
    edit.setValidator(validator)
    return edit


class TagSelector(QWidget):
    PAGE_SIZE = 100

    def __init__(
        self,
        repository: WatchedRepository,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.repository = repository
        self._page = 0
        self._has_more = False
        self._loading = False
        self._current_search = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("筛选已有标签")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.addAction(
            icon("fa6s.magnifying-glass", "#81918d"),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        self.filter_edit.textChanged.connect(self._filter_items)
        toolbar.addWidget(self.filter_edit, 1)

        self.new_tag_button = QPushButton("新建标签")
        self.new_tag_button.setObjectName("secondaryButton")
        self.new_tag_button.setIcon(icon("fa6s.plus"))
        self.new_tag_button.setIconSize(QSize(13, 13))
        self.new_tag_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_tag_button.clicked.connect(self._prompt_new_tag)
        toolbar.addWidget(self.new_tag_button)
        layout.addLayout(toolbar)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("tagCloudScroll")
        self.scroll.setFixedHeight(56)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.cloud = TagCloudWidget([])
        self.cloud.layout_changed.connect(self._sync_scroll_height)
        self.scroll.setWidget(self.cloud)
        self.scroll.verticalScrollBar().valueChanged.connect(
            self._scroll_changed
        )
        layout.addWidget(self.scroll)
        self._reset_query("")

    def _sync_scroll_height(self) -> None:
        height = min(max(self.cloud.height(), 56), 168)
        if self.scroll.height() != height:
            self.scroll.setFixedHeight(height)

    def _filter_items(self, text: str) -> None:
        self._reset_query(text)

    def _reset_query(self, search: str) -> None:
        self._current_search = search.strip()
        self._page = 1
        tags, total = self.repository.list_tags(
            self._page,
            self.PAGE_SIZE,
            search=self._current_search,
        )
        self.cloud.replace_tags(
            [(tag.name, tag.reference_count) for tag in tags],
            include_selected=not bool(self._current_search),
        )
        self._has_more = self._page * self.PAGE_SIZE < total
        self.scroll.verticalScrollBar().setValue(0)
        QTimer.singleShot(0, self._maybe_load_more)

    def _scroll_changed(self, value: int) -> None:
        bar = self.scroll.verticalScrollBar()
        if self._has_more and bar.maximum() - value <= 90:
            self._load_more()

    def _maybe_load_more(self) -> None:
        if not self._has_more or self._loading:
            return
        bar = self.scroll.verticalScrollBar()
        if bar.maximum() == 0 or bar.value() >= bar.maximum() - 90:
            self._load_more()
            QTimer.singleShot(0, self._maybe_load_more)

    def _load_more(self) -> None:
        if self._loading or not self._has_more:
            return
        self._loading = True
        try:
            next_page = self._page + 1
            tags, total = self.repository.list_tags(
                next_page,
                self.PAGE_SIZE,
                search=self._current_search,
            )
            self.cloud.append_tags(
                [(tag.name, tag.reference_count) for tag in tags]
            )
            self._page = next_page
            self._has_more = self._page * self.PAGE_SIZE < total
        finally:
            self._loading = False

    def set_checked_names(self, names: list[str]) -> None:
        selected: list[tuple[str, int]] = []
        for name in names:
            tag = self.repository.find_tag_by_name(name)
            selected.append(
                (name, tag.reference_count if tag is not None else 0)
            )
        self.cloud.set_checked_names(selected)
        self._reset_query(self.filter_edit.text())

    def selected_names(self) -> list[str]:
        return self.cloud.selected_names()

    def set_locked(self, locked: bool) -> None:
        self.filter_edit.setEnabled(not locked)
        self.new_tag_button.setEnabled(not locked)
        self.cloud.setEnabled(not locked)

    def add_new_tag(self, name: str) -> None:
        name = name.strip()
        if not name:
            return
        self.cloud.add_new_tag(name)
        self.filter_edit.clear()

    def _prompt_new_tag(self) -> None:
        name, accepted = TagNameDialog.get_text(
            self,
            "新建标签",
            "输入新标签名称：",
        )
        if not accepted:
            return
        name = name.strip()
        if not name:
            return
        existing = self.repository.find_tag_by_name(name)
        if existing is not None:
            self.cloud.select_tag(existing.name, existing.reference_count)
            self.filter_edit.clear()
            show_message(
                self,
                "标签已存在",
                "这个标签已经在列表中，并已为你勾选。",
                "info",
            )
            return
        self.add_new_tag(name)


class _FadeCloseButton(QPushButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._background_alpha = 76.0
        self._fade = QPropertyAnimation(self, b"backgroundAlpha", self)
        self._fade.setDuration(180)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setFixedSize(34, 34)
        self.setIcon(icon("fa6s.xmark", "#ffffff"))
        self.setIconSize(QSize(13, 13))
        self.setToolTip("关闭")
        self.setAccessibleName("关闭")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _get_background_alpha(self) -> float:
        return self._background_alpha

    def _set_background_alpha(self, value: float) -> None:
        self._background_alpha = max(0.0, min(float(value), 255.0))
        self.update()

    backgroundAlpha = Property(
        float,
        _get_background_alpha,
        _set_background_alpha,
    )

    def _animate_alpha(self, target: float) -> None:
        self._fade.stop()
        self._fade.setStartValue(self._background_alpha)
        self._fade.setEndValue(target)
        self._fade.start()

    def enterEvent(self, event: object) -> None:
        self._animate_alpha(224.0)
        super().enterEvent(event)

    def leaveEvent(self, event: object) -> None:
        self._animate_alpha(76.0)
        super().leaveEvent(event)

    def paintEvent(self, event: object) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        background = QColor(0, 0, 0)
        background.setAlpha(round(self._background_alpha))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(
            self.rect().adjusted(0, 0, -1, -1),
            10,
            10,
        )
        self.icon().paint(
            painter,
            self.rect().adjusted(9, 9, -9, -9),
        )


class FullImageDialog(OutsideClickCloseMixin, QDialog):
    SHADOW_MARGIN = 18
    PIXEL_RATIO = 2

    def __init__(
        self,
        loader: ImageLoader,
        image_url: str,
        title: str = "",
        parent: QWidget | None = None,
        *,
        source_rect: QRect | None = None,
        source_pixmap: QPixmap | None = None,
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog,
        )
        del title
        self.loader = loader
        self._parent_window = parent
        self.setModal(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._available_geometry = _available_overlay_geometry(parent)
        self._closing = False
        self._animating = False
        self._entered = False
        self._has_image = False
        self._finished = False
        self._show_requested = False
        self._source_rect_global = source_rect
        self._source_pixmap = source_pixmap
        self._motion: MotionSnapshot | None = None
        self._motion_animation = QPropertyAnimation(self)
        self._motion_animation.finished.connect(
            self._on_animation_finished
        )
        self._motion_animation.valueChanged.connect(
            self._sync_close_button_position
        )
        self._animation_callback: object | None = None
        self._source_geometry = self._window_rect_for_source(source_rect)
        self._target_geometry = self._source_geometry
        self.setGeometry(self._source_geometry)

        self.image_label = PosterLabel(
            "", self, cover=False, clickable=False
        )
        self.image_label.setObjectName("imagePopup")
        self._outside_click_widget = self.image_label
        self.image_label.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        self.image_label.hide()

        self.close_button = _FadeCloseButton(self)
        self.close_button.clicked.connect(self._close_animated)
        self._position_close_button()

        if source_pixmap is not None and not source_pixmap.isNull():
            self._motion = MotionSnapshot(source_pixmap, 12, self)
            self._motion.setGeometry(self._inner_rect())
            self._sync_close_button_position()

        loader.load(
            image_url,
            self._decode_target_size(),
            self._set_image,
            cover=False,
        )
        self.enable_outside_click_close()

    def show(self) -> None:
        if not self._has_image:
            self._show_requested = True
            return
        super().show()

    def _display_size_limit(self) -> QSize:
        available = self._available_geometry
        if (
            self._parent_window is not None
            and self._parent_window.height() > 0
        ):
            reference_height = self._parent_window.height()
        else:
            reference_height = max(available.height() - 96, 480)
        height = min(
            max(reference_height, 320),
            max(available.height() - 48, 320),
        )
        return QSize(
            max(available.width() - 48, 320),
            height,
        )

    def _decode_target_size(self) -> QSize:
        display = self._display_size_limit()
        return QSize(
            display.width() * self.PIXEL_RATIO,
            display.height() * self.PIXEL_RATIO,
        )

    def _window_rect_for_image(self, image_size: QSize) -> QRect:
        margin = self.SHADOW_MARGIN
        width = image_size.width() + margin * 2
        height = image_size.height() + margin * 2
        available = self._available_geometry
        x = available.x() + (available.width() - width) // 2
        y = available.y() + (available.height() - height) // 2
        return QRect(x, y, width, height)

    def _window_rect_for_source(self, source_rect: QRect | None) -> QRect:
        margin = self.SHADOW_MARGIN
        if source_rect is not None and source_rect.isValid():
            return QRect(
                source_rect.topLeft() - QPoint(margin, margin),
                source_rect.size() + QSize(margin * 2, margin * 2),
            )
        available = self._available_geometry
        width = min(max(available.width() // 4, 240), 360)
        height = min(max(available.height() // 3, 300), 480)
        rect = QRect(0, 0, width + margin * 2, height + margin * 2)
        rect.moveCenter(available.center())
        return rect

    def _inner_rect(self) -> QRect:
        margin = self.SHADOW_MARGIN
        return self.rect().adjusted(margin, margin, -margin, -margin)

    def _image_rect_in_window(self, window_rect: QRect) -> QRect:
        margin = self.SHADOW_MARGIN
        return QRect(
            margin,
            margin,
            max(window_rect.width() - margin * 2, 1),
            max(window_rect.height() - margin * 2, 1),
        )

    def _image_rect_in_union(
        self,
        window_rect: QRect,
        union_rect: QRect,
    ) -> QRect:
        return self._image_rect_in_window(window_rect).translated(
            window_rect.topLeft() - union_rect.topLeft()
        )

    def _position_close_button(self) -> None:
        self._sync_close_button_position()

    def _sync_close_button_position(self, value: object = None) -> None:
        del value
        button = getattr(self, "close_button", None)
        if button is None:
            return
        motion = getattr(self, "_motion", None)
        image_label = getattr(self, "image_label", None)
        if motion is not None and motion.isVisible():
            image_rect = motion.geometry()
        elif image_label is not None and image_label.isVisible():
            image_rect = image_label.geometry()
        else:
            image_rect = self.rect().adjusted(
                self.SHADOW_MARGIN,
                self.SHADOW_MARGIN,
                -self.SHADOW_MARGIN,
                -self.SHADOW_MARGIN,
            )
        button.move(
            image_rect.right() - button.width() - 8,
            image_rect.top() + 8,
        )

    def _set_image(self, pixmap: QPixmap | None) -> None:
        if pixmap is None or pixmap.isNull():
            self._close_animated()
            return
        display = pixmap.scaled(
            self._display_size_limit(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._target_geometry = self._window_rect_for_image(display.size())
        union_rect = self._source_geometry.united(self._target_geometry)
        self.setGeometry(union_rect)
        target = self._image_rect_in_union(
            self._target_geometry,
            union_rect,
        )
        self.image_label.set_pixmap(display)
        self.image_label.setGeometry(target)
        self.image_label.hide()
        if self._motion is None:
            self._motion = MotionSnapshot(display, 12, self)
        else:
            self._motion.set_pixmap(display)
        self._motion.setGeometry(
            self._image_rect_in_union(
                self._source_geometry,
                union_rect,
            )
        )
        self._motion.show()
        self._motion.raise_()
        self._sync_close_button_position()
        self.close_button.raise_()
        self._has_image = True
        if self._show_requested:
            self.show()
        elif self.isVisible():
            QTimer.singleShot(0, self._animate_in)

    def _animate_in(self) -> None:
        if self._entered or self._closing or not self._has_image:
            return
        self._entered = True
        if self._motion is None:
            return
        target_window = self._target_geometry
        union_rect = self.geometry()
        start = self._image_rect_in_union(
            self._source_geometry,
            union_rect,
        )
        target = self._image_rect_in_union(
            target_window,
            union_rect,
        )
        self._motion.setGeometry(start)
        self._motion.show()
        self._motion.raise_()
        self._sync_close_button_position()
        self._run_animation(
            self._motion,
            start,
            target,
            320,
            QEasingCurve.Type.OutCubic,
            self._finish_enter,
        )

    def _finish_enter(self) -> None:
        if self._motion is not None:
            self._motion.hide()
        self.image_label.show()
        self.image_label.raise_()
        self._sync_close_button_position()
        self.close_button.raise_()
        self._entered = True

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        if (
            not self._animating
            and self._motion is not None
            and self._motion.isVisible()
        ):
            self._motion.setGeometry(self._inner_rect())
            self._sync_close_button_position()

    def _run_animation(
        self,
        widget: QWidget,
        start: QRect,
        end: QRect,
        duration: int,
        easing: QEasingCurve.Type,
        finished: object | None = None,
    ) -> None:
        self._animation_callback = None
        self._motion_animation.stop()
        self._motion_animation.setTargetObject(widget)
        self._motion_animation.setPropertyName(QByteArray(b"geometry"))
        self._motion_animation.setDuration(duration)
        self._motion_animation.setStartValue(start)
        self._motion_animation.setEndValue(end)
        self._motion_animation.setEasingCurve(easing)
        self._animating = True
        self._animation_callback = finished
        self._motion_animation.start()
        self._sync_close_button_position()

    def _on_animation_finished(self) -> None:
        callback = self._animation_callback
        self._animation_callback = None
        self._animating = False
        if callable(callback):
            QTimer.singleShot(0, callback)

    def showEvent(self, event: object) -> None:
        super().showEvent(event)
        self.close_button.show()
        self._sync_close_button_position()
        self.close_button.raise_()
        if self._has_image:
            QTimer.singleShot(0, self._animate_in)

    def _close_animated(self) -> None:
        if self._closing:
            return
        self._closing = True
        if not self.isVisible():
            self._finish_dialog()
            return
        self._animation_callback = None
        self._motion_animation.stop()
        self._animating = False

        if self.image_label.isVisible():
            pixmap = safe_grab(self.image_label)
            current_global = self.image_label.geometry().translated(
                self.geometry().topLeft()
            )
            self.image_label.hide()
        elif self._motion is not None:
            pixmap = self._motion.pixmap()
            current_global = self._motion.geometry().translated(
                self.geometry().topLeft()
            )
        else:
            self._finish_dialog()
            return
        if self._motion is None:
            self._motion = MotionSnapshot(pixmap, 12, self)
        else:
            self._motion.set_pixmap(pixmap)
        source_window = self._source_geometry
        union_rect = self.geometry().united(source_window)
        self.setGeometry(union_rect)
        start = current_global.translated(-union_rect.topLeft())
        target = self._image_rect_in_union(
            source_window,
            union_rect,
        )
        self._motion.setGeometry(start)
        self._motion.show()
        self._motion.raise_()
        self._sync_close_button_position()
        self._run_animation(
            self._motion,
            start,
            target,
            250,
            QEasingCurve.Type.InCubic,
            self._finish_dialog,
        )

    def _finish_dialog(self) -> None:
        if self._finished:
            return
        self._finished = True
        if self._motion is not None:
            self._motion.hide()
        QDialog.reject(self)

    def mousePressEvent(self, event: object) -> None:
        active_rect = (
            self.image_label.geometry()
            if self.image_label.isVisible()
            else (
                self._motion.geometry()
                if self._motion is not None and self._motion.isVisible()
                else QRect()
            )
        )
        if not active_rect.contains(event.position().toPoint()):
            self._close_animated()

    def keyPressEvent(self, event: object) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._close_animated()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event: object) -> None:
        if self._finished:
            event.accept()
            return
        event.ignore()
        self._close_animated()

    def reject(self) -> None:
        self._close_animated()


class WorkEditorDialog(OutsideClickCloseMixin, QDialog):
    def __init__(
        self,
        repository: WatchedRepository,
        *,
        default_status_code: int,
        detail: WorkDetail | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("editorDialog")
        self.repository = repository
        self.detail = detail
        self._edit_mode = detail is not None
        self.result_data: WorkInput | None = None
        self._bgm_subject_data: BgmSubjectData | None = None
        self._base_subject_staff = "[]"
        self._existing_staff_pairs: list[tuple[str, str]] = []
        self._initial_staff_text = ""
        self._bgm_subject_loader = BgmSubjectAsyncLoader(self)
        self._image_localizer = ImageLocalizer(self)
        self._localizing_image_url = ""
        self._localized_image_url = ""
        self.localize_image_check: QCheckBox | None = None
        self.localize_image_button: QPushButton | None = None
        self._image_localizer.succeeded.connect(
            self._image_localization_succeeded
        )
        self._image_localizer.failed.connect(
            self._image_localization_failed
        )
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("编辑作品" if detail else "新增作品")
        self.setModal(True)
        self.resize(928, 808)
        self.setMinimumSize(808, 648)

        overlay = QVBoxLayout(self)
        overlay.setContentsMargins(14, 14, 14, 14)
        overlay.setSpacing(0)
        self.shell = QFrame(self)
        self.shell.setObjectName("editorShell")
        self._outside_click_widget = self.shell
        self.enable_outside_click_close()
        shell_shadow = QGraphicsDropShadowEffect(self.shell)
        shell_shadow.setBlurRadius(42)
        shell_shadow.setOffset(0, 12)
        shell_shadow.setColor(QColor(0, 0, 0, 95))
        self.shell.setGraphicsEffect(shell_shadow)
        overlay.addWidget(self.shell)

        root = QVBoxLayout(self.shell)
        root.setContentsMargins(24, 18, 24, 20)
        root.setSpacing(14)

        header_host = QWidget()
        header_layout = QHBoxLayout(header_host)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(10)
        heading = QLabel("编辑作品" if detail else "新增作品")
        heading.setObjectName("pageTitle")
        header_layout.addWidget(heading)
        header_layout.addStretch()
        close_button = QPushButton()
        close_button.setObjectName("iconButton")
        close_button.setToolTip("关闭")
        close_button.setIcon(icon("fa6s.xmark", "#52645f"))
        close_button.setIconSize(QSize(13, 13))
        close_button.setFixedSize(34, 34)
        close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        close_button.clicked.connect(self.reject)
        header_layout.addWidget(close_button)
        root.addWidget(header_host)
        self._drag_sources = {header_host, heading}
        header_host.installEventFilter(self)
        heading.installEventFilter(self)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(2, 2, 12, 10)
        content_layout.setSpacing(16)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        section_one = QLabel("作品信息")
        section_one.setObjectName("editorSection")
        content_layout.addWidget(section_one)

        self.name_edit = QLineEdit()
        self.name_cn_edit = QLineEdit()
        self.type_combo = StyledComboBox()
        for code, label in SUBJECT_TYPES.items():
            self.type_combo.addItem(label, code)
        self.air_date_edit = QLineEdit()
        self.air_date_edit.setPlaceholderText("例如 2026-10-03")
        self.image_url_edit = QLineEdit()
        self.image_url_edit.setPlaceholderText("https://...")
        self.total_episodes_spin = _unknown_spin()
        self.total_volumes_spin = _unknown_spin()
        self.score_edit = _optional_rating_edit()
        self.bgm_subject_id_edit = QLineEdit()
        self.bgm_subject_id_edit.setPlaceholderText("例如 123456")
        self.bgm_fetch_status = QLabel("")
        self.bgm_fetch_status.setObjectName("bgmFetchStatus")
        self.bgm_fetch_status.setVisible(False)

        image_url_host = QWidget()
        image_url_layout = QHBoxLayout(image_url_host)
        image_url_layout.setContentsMargins(0, 0, 0, 0)
        image_url_layout.setSpacing(10)
        image_url_layout.addWidget(self.image_url_edit, 1)
        if detail is None:
            self.localize_image_check = QCheckBox("保存至本地")
            self.localize_image_check.setChecked(False)
            image_url_layout.addWidget(self.localize_image_check)
        else:
            self.localize_image_button = QPushButton("保存至本地")
            self.localize_image_button.setObjectName("secondaryButton")
            self.localize_image_button.setIcon(
                icon("fa6s.download", "#52645f")
            )
            self.localize_image_button.setIconSize(QSize(13, 13))
            self.localize_image_button.setCursor(
                Qt.CursorShape.PointingHandCursor
            )
            image_url_layout.addWidget(self.localize_image_button)

        basic_grid = QGridLayout()
        basic_grid.setHorizontalSpacing(16)
        basic_grid.setVerticalSpacing(12)
        basic_grid.setColumnStretch(0, 1)
        basic_grid.setColumnStretch(1, 1)
        basic_grid.addWidget(_field_box("作品名称 *", self.name_edit), 0, 0)
        basic_grid.addWidget(_field_box("中文名称", self.name_cn_edit), 0, 1)
        basic_grid.addWidget(_field_box("作品类型", self.type_combo), 1, 0)
        basic_grid.addWidget(_field_box("放送日期", self.air_date_edit), 1, 1)
        basic_grid.addWidget(_field_box("总集数", self.total_episodes_spin), 2, 0)
        basic_grid.addWidget(_field_box("总卷数", self.total_volumes_spin), 2, 1)
        basic_grid.addWidget(_field_box("作品评分", self.score_edit), 3, 0)
        basic_grid.addWidget(
            _field_box("BGM 条目 ID", self.bgm_subject_id_edit), 3, 1
        )
        basic_grid.addWidget(
            _field_box("图片 URL", image_url_host),
            4,
            0,
            1,
            2,
        )
        basic_grid.addWidget(self.bgm_fetch_status, 5, 0, 1, 2)
        content_layout.addLayout(basic_grid)

        content_layout.addWidget(_divider())
        section_two = QLabel("观看信息")
        section_two.setObjectName("editorSection")
        content_layout.addWidget(section_two)

        self.status_combo = StyledComboBox()
        if (
            self._edit_mode
            and detail is not None
            and detail.record.watched_status_code not in WATCHED_STATUSES
        ):
            self.status_combo.addItem("未设置", -1)
        for code, label in WATCHED_STATUSES.items():
            self.status_combo.addItem(label, code)
        self.ep_status_spin = _unknown_spin()
        self.ep_status_spin.setSpecialValueText("未记录")
        self.vol_status_spin = _unknown_spin()
        self.vol_status_spin.setSpecialValueText("未记录")
        self.rate_edit = _optional_rating_edit()
        self.private_combo = StyledComboBox()
        self.private_combo.addItem("未设置", -1)
        self.private_combo.addItem("公开", 0)
        self.private_combo.addItem("私密", 1)
        self.comment_edit = QPlainTextEdit()
        self.comment_edit.setFixedHeight(76)
        self.comment_edit.setTabChangesFocus(True)

        watch_grid = QGridLayout()
        watch_grid.setHorizontalSpacing(16)
        watch_grid.setVerticalSpacing(12)
        watch_grid.setColumnStretch(0, 1)
        watch_grid.setColumnStretch(1, 1)
        watch_grid.addWidget(_field_box("菜单状态", self.status_combo), 0, 0)
        watch_grid.addWidget(_field_box("私密状态", self.private_combo), 0, 1)
        watch_grid.addWidget(_field_box("已完成集数", self.ep_status_spin), 1, 0)
        watch_grid.addWidget(_field_box("已完成卷数", self.vol_status_spin), 1, 1)
        watch_grid.addWidget(_field_box("个人评分", self.rate_edit), 2, 0)
        watch_grid.addWidget(_field_box("备注", self.comment_edit), 2, 1)
        content_layout.addLayout(watch_grid)

        content_layout.addWidget(_divider())
        section_three = QLabel("作品概述")
        section_three.setObjectName("editorSection")
        content_layout.addWidget(section_three)
        self.summary_edit = QPlainTextEdit()
        self.summary_edit.setFixedHeight(112)
        self.summary_edit.setTabChangesFocus(True)
        content_layout.addWidget(self.summary_edit)

        content_layout.addWidget(_divider())
        section_four = QLabel("标签与演职员")
        section_four.setObjectName("editorSection")
        content_layout.addWidget(section_four)

        self.tag_selector = TagSelector(repository, self)
        self.staff_edit = QPlainTextEdit()
        self.staff_edit.setPlaceholderText("每行：职务 | 姓名")
        self.cast_edit = QPlainTextEdit()
        self.cast_edit.setPlaceholderText("每行：角色 | 配音演员")
        for edit in (self.staff_edit, self.cast_edit):
            edit.setFixedHeight(122)
            edit.setTabChangesFocus(True)

        content_layout.addWidget(_field_box("标签", self.tag_selector))

        relations = QHBoxLayout()
        relations.setSpacing(12)
        relations.addWidget(_field_box("Staff", self.staff_edit), 1)
        relations.addWidget(_field_box("Cast", self.cast_edit), 1)
        content_layout.addLayout(relations)
        content_layout.addStretch()

        footer = QHBoxLayout()
        footer.addStretch()
        cancel_button = QPushButton("取消")
        cancel_button.setObjectName("secondaryButton")
        cancel_button.setIcon(icon("fa6s.xmark", "#52645f"))
        cancel_button.setIconSize(QSize(13, 13))
        cancel_button.clicked.connect(self.reject)
        self.save_button = QPushButton("保存")
        self.save_button.setObjectName("primaryButton")
        self.save_button.setIcon(icon("fa6s.check", "#ffffff"))
        self.save_button.setIconSize(QSize(13, 13))
        self.save_button.clicked.connect(self._save)
        footer.addWidget(cancel_button)
        footer.addWidget(self.save_button)
        root.addLayout(footer)

        self._bgm_subject_loader.succeeded.connect(
            self._bgm_subject_fetch_succeeded
        )
        self._bgm_subject_loader.failed.connect(
            self._bgm_subject_fetch_failed
        )

        if detail is not None:
            self._populate(detail)
            self._set_bgm_fields_locked(False)
            self.bgm_subject_id_edit.setReadOnly(True)
            self.name_edit.setReadOnly(True)
            self.bgm_subject_id_edit.setToolTip(
                "编辑作品时不能修改 BGM 条目 ID"
            )
            if detail.subject.bgm_subject_id is not None:
                self.staff_edit.setPlaceholderText("每行：key：value")
            if self.localize_image_button is not None:
                self.localize_image_button.clicked.connect(
                    self._localize_edit_image
                )
                self.image_url_edit.textChanged.connect(
                    self._update_image_localization_button
                )
                self._update_image_localization_button(
                    self.image_url_edit.text()
                )
        else:
            self._select_combo_value(self.type_combo, 2)
            self._select_combo_value(self.status_combo, default_status_code)
            self.bgm_subject_id_edit.textChanged.connect(
                self._on_bgm_subject_id_changed
            )
            self.bgm_subject_id_edit.editingFinished.connect(
                self._start_bgm_subject_fetch
            )
        enable_text_selection(self)

    @property
    def localize_image_on_save(self) -> bool:
        return bool(
            self.localize_image_check is not None
            and self.localize_image_check.isChecked()
        )

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        if (
            watched in self._drag_sources
            and event.type() == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
        ):
            handle = self.windowHandle()
            if handle is not None:
                handle.startSystemMove()
                return True
        return super().eventFilter(watched, event)

    @staticmethod
    def _select_combo_value(combo: QComboBox, value: int) -> None:
        index = combo.findData(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _populate(self, detail: WorkDetail) -> None:
        subject = detail.subject
        record = detail.record
        self._base_subject_staff = subject.base_subject_staff or "[]"
        self._existing_staff_pairs = [
            (item.role, item.name) for item in detail.staff
        ]
        self.name_edit.setText(subject.name)
        self.name_cn_edit.setText(subject.name_cn)
        self._select_combo_value(self.type_combo, subject.subject_type_code)
        self.air_date_edit.setText(subject.air_date)
        self.image_url_edit.setText(subject.image_url)
        self.total_episodes_spin.setValue(subject.total_episodes)
        self.total_volumes_spin.setValue(subject.total_volumes)
        self.bgm_subject_id_edit.setText(
            str(subject.bgm_subject_id)
            if subject.bgm_subject_id is not None
            else ""
        )
        self.score_edit.setText(
            f"{subject.score:.2f}" if subject.score >= 0 else ""
        )
        self._select_combo_value(
            self.status_combo, record.watched_status_code
        )
        self.ep_status_spin.setValue(record.ep_status)
        self.vol_status_spin.setValue(record.vol_status)
        self.rate_edit.setText(
            f"{record.rate:.2f}" if record.rate >= 0 else ""
        )
        self._select_combo_value(self.private_combo, record.is_private)
        self.comment_edit.setPlainText(record.comment)
        self.summary_edit.setPlainText(subject.summary)
        self.tag_selector.set_checked_names([tag.name for tag in detail.tags])
        infobox_staff = parse_staff_infobox(self._base_subject_staff)
        if subject.bgm_subject_id is not None and infobox_staff:
            self.staff_edit.setPlainText(
                staff_infobox_text(self._base_subject_staff)
            )
        elif subject.bgm_subject_id is not None and detail.staff:
            self.staff_edit.setPlainText(
                "\n".join(
                    f"{item.role}：{item.name}" for item in detail.staff
                )
            )
        else:
            self.staff_edit.setPlainText(
                "\n".join(
                    f"{item.role} | {item.name}" for item in detail.staff
                )
            )
        self._initial_staff_text = self.staff_edit.toPlainText()
        self.cast_edit.setPlainText(
            "\n".join(
                f"{item.character_name} | {item.actor_name}"
                for item in detail.cast
            )
        )

    def _set_bgm_fields_locked(self, locked: bool) -> None:
        for edit in (
            self.name_edit,
            self.name_cn_edit,
            self.air_date_edit,
            self.image_url_edit,
            self.summary_edit,
            self.staff_edit,
        ):
            edit.setReadOnly(locked)
        self.total_episodes_spin.setReadOnly(locked)
        self.staff_edit.setPlaceholderText(
            "" if locked else "每行：职务 | 姓名"
        )
        self.tag_selector.set_locked(locked)

    def _set_bgm_fetch_status(self, text: str, *, error: bool = False) -> None:
        self.bgm_fetch_status.setText(text)
        self.bgm_fetch_status.setProperty(
            "error", "true" if error else "false"
        )
        self.bgm_fetch_status.setVisible(bool(text))
        style = self.bgm_fetch_status.style()
        if style is not None:
            style.unpolish(self.bgm_fetch_status)
            style.polish(self.bgm_fetch_status)

    def _on_bgm_subject_id_changed(self, text: str) -> None:
        if self._edit_mode:
            return
        self._bgm_subject_loader.cancel()
        if self._bgm_subject_data is not None:
            staff_pairs = parse_staff_infobox(
                self._bgm_subject_data.base_subject_staff
            )
            self.staff_edit.setPlainText(
                "\n".join(f"{key} | {value}" for key, value in staff_pairs)
            )
        self._bgm_subject_data = None
        self._base_subject_staff = "[]"
        self._set_bgm_fields_locked(False)
        self._set_bgm_fetch_status("")
        self.save_button.setEnabled(True)

    def _start_bgm_subject_fetch(self) -> None:
        if self._edit_mode:
            return
        try:
            subject_id = self._optional_bgm_subject_id(
                self.bgm_subject_id_edit
            )
        except ValueError as error:
            self._set_bgm_fields_locked(False)
            self._set_bgm_fetch_status("")
            self.save_button.setEnabled(True)
            show_message(self, "无法读取 BGM 条目", str(error), "warning")
            return
        if subject_id is None:
            self._set_bgm_fields_locked(False)
            self._set_bgm_fetch_status("")
            self.save_button.setEnabled(True)
            return
        if self._bgm_subject_loader.is_loading:
            return
        if (
            self._bgm_subject_data is not None
            and self._bgm_subject_data.bgm_subject_id == subject_id
        ):
            return

        self._set_bgm_fields_locked(True)
        self._set_bgm_fetch_status("正在读取 BGM 条目信息...")
        self.save_button.setEnabled(False)
        self._bgm_subject_loader.fetch(subject_id)

    def _bgm_subject_fetch_succeeded(
        self, subject_id: int, result: object
    ) -> None:
        try:
            current_id = self._optional_bgm_subject_id(
                self.bgm_subject_id_edit
            )
        except ValueError:
            return
        if current_id != subject_id:
            return
        if not isinstance(result, BgmSubjectData):
            self._bgm_subject_fetch_failed(
                subject_id, "BGM 条目响应格式不正确"
            )
            return
        self._bgm_subject_data = result
        self._base_subject_staff = result.base_subject_staff
        self.name_edit.setText(result.name)
        self.name_cn_edit.setText(result.name_cn)
        self.air_date_edit.setText(result.air_date)
        self.summary_edit.setPlainText(result.summary)
        self.total_episodes_spin.setValue(result.total_episodes)
        self.image_url_edit.setText(result.image_url)
        self.tag_selector.set_checked_names(result.tags)
        self.staff_edit.setPlainText(
            staff_infobox_text(result.base_subject_staff)
        )
        self._set_bgm_fields_locked(True)
        self._set_bgm_fetch_status("")
        self.save_button.setEnabled(True)

    def _bgm_subject_fetch_failed(
        self, subject_id: int, message: str
    ) -> None:
        try:
            current_id = self._optional_bgm_subject_id(
                self.bgm_subject_id_edit
            )
        except ValueError:
            current_id = None
        if current_id != subject_id:
            return
        self._bgm_subject_data = None
        self._base_subject_staff = "[]"
        self._set_bgm_fields_locked(True)
        self._set_bgm_fetch_status("读取 BGM 条目信息失败", error=True)
        self.save_button.setEnabled(False)
        show_message(self, "读取 BGM 条目失败", message, "error")

    def _update_image_localization_button(self, text: str) -> None:
        button = self.localize_image_button
        if button is None or self._localizing_image_url:
            return
        image_url = text.strip()
        if image_url and image_url == self._localized_image_url:
            button.setText("已保存至本地")
            button.setEnabled(False)
            return
        button.setText("保存至本地")
        button.setEnabled(bool(image_url))

    def _localize_edit_image(self) -> None:
        if self.detail is None or self.localize_image_button is None:
            return
        image_url = self.image_url_edit.text().strip()
        if not image_url:
            show_message(
                self,
                "无法本地化图片",
                "图片 URL 不能为空",
                "warning",
            )
            self.image_url_edit.setFocus()
            return

        self._localizing_image_url = image_url
        self.localize_image_button.setEnabled(False)
        self.localize_image_button.setText("正在保存...")
        self.image_url_edit.setEnabled(False)
        self.save_button.setEnabled(False)
        self._image_localizer.localize(
            self.detail.subject.id,
            self.detail.subject.name,
            image_url,
        )

    def _image_localization_succeeded(
        self,
        subject_id: int,
        image_url: str,
        image_url_local: str,
    ) -> None:
        if (
            self.detail is None
            or subject_id != self.detail.subject.id
            or image_url != self._localizing_image_url
        ):
            return
        try:
            updated = self.repository.update_subject_image_localization(
                subject_id,
                image_url,
                image_url_local,
                commit_image_url=True,
            )
        except Exception as error:
            self._finish_edit_image_localization()
            show_message(self, "图片本地化失败", str(error), "error")
            return

        self._localizing_image_url = ""
        self.image_url_edit.setEnabled(True)
        self.save_button.setEnabled(True)
        if not updated:
            self._update_image_localization_button(
                self.image_url_edit.text()
            )
            show_message(
                self,
                "图片本地化失败",
                "没有找到对应作品",
                "error",
            )
            return

        self._localized_image_url = image_url
        self.detail.subject.image_url = image_url
        self.detail.subject.image_url_local = image_url_local
        self._update_image_localization_button(image_url)

    def _image_localization_failed(
        self,
        subject_id: int,
        image_url: str,
        message: str,
    ) -> None:
        if (
            self.detail is None
            or subject_id != self.detail.subject.id
            or image_url != self._localizing_image_url
        ):
            return
        self._finish_edit_image_localization()
        show_message(self, "图片本地化失败", message, "error")

    def _finish_edit_image_localization(self) -> None:
        self._localizing_image_url = ""
        self.image_url_edit.setEnabled(True)
        self.save_button.setEnabled(True)
        self._update_image_localization_button(self.image_url_edit.text())

    def reject(self) -> None:
        self._bgm_subject_loader.cancel()
        self._image_localizer.cancel_all()
        super().reject()

    def closeEvent(self, event: object) -> None:
        self._bgm_subject_loader.cancel()
        self._image_localizer.cancel_all()
        super().closeEvent(event)

    @staticmethod
    def _parse_pairs(text: str, label: str) -> list[tuple[str, str]]:
        pairs: list[tuple[str, str]] = []
        for line_number, raw in enumerate(text.splitlines(), start=1):
            line = raw.strip()
            if not line:
                continue
            parts = re.split(r"[|｜]", line, maxsplit=1)
            if len(parts) != 2:
                raise ValueError(f"{label} 第 {line_number} 行需要写成：左侧 | 右侧")
            pairs.append((parts[0].strip(), parts[1].strip()))
        return pairs

    @staticmethod
    def _optional_rating_value(edit: QLineEdit, label: str) -> float:
        text = edit.text().strip()
        if not text:
            return -1.0
        try:
            value = float(text)
        except ValueError as error:
            raise ValueError(f"{label}格式不正确") from error
        if not 0 <= value <= 100:
            raise ValueError(f"{label}需要在 0 到 100 之间")
        return round(value, 2)

    @staticmethod
    def _optional_bgm_subject_id(edit: QLineEdit) -> int | None:
        text = edit.text().strip()
        if not text:
            return None
        try:
            value = int(text)
        except ValueError as error:
            raise ValueError("BGM 条目 ID 格式不正确") from error
        if value <= 0:
            raise ValueError("BGM 条目 ID 需要为正整数")
        return value

    def _save(self) -> None:
        try:
            bgm_subject_id = self._optional_bgm_subject_id(
                self.bgm_subject_id_edit
            )
        except ValueError as error:
            show_message(self, "无法保存", str(error), "warning")
            return
        if not self._edit_mode and bgm_subject_id is not None:
            data = self._bgm_subject_data
            if data is None or data.bgm_subject_id != bgm_subject_id:
                show_message(
                    self,
                    "无法保存",
                    "请等待 BGM 条目信息读取成功，或清空 BGM 条目 ID",
                    "warning",
                )
                return

        if (
            not self._edit_mode
            and self.localize_image_on_save
            and not self.image_url_edit.text().strip()
        ):
            show_message(
                self,
                "无法保存",
                "开启图片本地化时，图片 URL 不能为空",
                "warning",
            )
            self.image_url_edit.setFocus()
            return

        name = self.name_edit.text().strip()
        if not name:
            show_message(
                self, "无法保存", "作品名称不能为空", "warning"
            )
            self.name_edit.setFocus()
            return

        total_episodes = self.total_episodes_spin.value()
        ep_status = self.ep_status_spin.value()
        if (
            total_episodes >= 0
            and ep_status >= 0
            and ep_status > total_episodes
        ):
            show_message(
                self,
                "无法保存",
                "已完成集数不能大于总集数",
                "warning",
            )
            self.ep_status_spin.setFocus()
            return

        try:
            score = self._optional_rating_value(self.score_edit, "作品评分")
            rate = self._optional_rating_value(self.rate_edit, "个人评分")
            cast = self._parse_pairs(self.cast_edit.toPlainText(), "Cast")
            manual_staff = (
                self._parse_pairs(self.staff_edit.toPlainText(), "Staff")
                if bgm_subject_id is None
                else []
            )
            edited_infobox_staff = (
                staff_infobox_json_from_text(
                    self.staff_edit.toPlainText()
                )
                if (
                    self._edit_mode
                    and bgm_subject_id is not None
                    and self.staff_edit.toPlainText()
                    != self._initial_staff_text
                )
                else None
            )
        except ValueError as error:
            show_message(self, "无法保存", str(error), "warning")
            return

        base_subject_staff = "[]"
        if bgm_subject_id is None:
            staff = manual_staff
        elif self._bgm_subject_data is not None:
            base_subject_staff = self._bgm_subject_data.base_subject_staff
            staff = []
        elif edited_infobox_staff is not None:
            base_subject_staff = edited_infobox_staff
            staff = []
        else:
            base_subject_staff = (
                self._base_subject_staff.strip() or "[]"
            )
            staff = (
                []
                if parse_staff_infobox(base_subject_staff)
                else list(self._existing_staff_pairs)
            )

        subject_type_code = int(self.type_combo.currentData())
        watched_status_code = int(self.status_combo.currentData())
        self.result_data = WorkInput(
            name=name,
            name_cn=self.name_cn_edit.text().strip(),
            summary=self.summary_edit.toPlainText().strip(),
            image_url=self.image_url_edit.text().strip(),
            air_date=self.air_date_edit.text().strip(),
            total_episodes=total_episodes,
            total_volumes=self.total_volumes_spin.value(),
            score=score,
            subject_type_code=subject_type_code,
            watched_status_code=watched_status_code,
            ep_status=ep_status,
            vol_status=self.vol_status_spin.value(),
            rate=rate,
            comment=self.comment_edit.toPlainText().strip(),
            is_private=int(self.private_combo.currentData()),
            tags=self.tag_selector.selected_names(),
            staff=staff,
            cast=cast,
            bgm_subject_id=bgm_subject_id,
            base_subject_staff=base_subject_staff,
        )
        self.accept()


class DetailDialog(OutsideClickCloseMixin, QDialog):
    SHADOW_MARGIN = 18
    POSTER_MAX_WIDTH = 360
    POSTER_MAX_HEIGHT = 410
    PIXEL_RATIO = 2

    def __init__(
        self,
        repository: WatchedRepository,
        loader: ImageLoader,
        subject_id: int,
        parent: QWidget | None = None,
        *,
        source_rect: QRect | None = None,
        source_pixmap: QPixmap | None = None,
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog,
        )
        self.setObjectName("detailDialog")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.repository = repository
        self.loader = loader
        self.subject_id = subject_id
        self.data_changed = False
        self.detail: WorkDetail | None = None
        self._palette: DetailPalette = default_detail_palette()
        self._tag_labels: list[tuple[QLabel, str, int]] = []
        self._closing = False
        self._animating = False
        self._entered = False
        self._finished = False
        self._source_rect_global = source_rect
        self._source_pixmap = source_pixmap
        self._motion: MotionSnapshot | None = None
        self._motion_animation = QPropertyAnimation(self)
        self._motion_animation.finished.connect(
            self._on_animation_finished
        )
        self._animation_callback: object | None = None
        self._poster: PosterLabel | None = None
        self.setModal(True)
        self._available_geometry = _available_overlay_geometry(parent)
        self._position_window()

        self.card = QFrame(self)
        self.card.setObjectName("detailCard")
        self._outside_click_widget = self.card
        self.enable_outside_click_close()
        card_shadow = QGraphicsDropShadowEffect(self.card)
        card_shadow.setBlurRadius(54)
        card_shadow.setOffset(0, 18)
        card_shadow.setColor(QColor(0, 0, 0, 105))
        self.card.setGraphicsEffect(card_shadow)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("detailScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.content = QWidget()
        self.content.setObjectName("detailContent")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(28, 24, 28, 20)
        self.content_layout.setSpacing(18)
        self.scroll.setWidget(self.content)
        card_layout.addWidget(self.scroll, 1)

        self.footer_surface = QFrame()
        self.footer_surface.setObjectName("detailFooter")
        footer = QHBoxLayout(self.footer_surface)
        footer.setContentsMargins(28, 12, 28, 12)
        footer.setSpacing(10)
        self.delete_button = QPushButton("删除作品")
        self.delete_button.setObjectName("dangerButton")
        self.delete_button.setIcon(icon("fa6s.trash", "#b44736"))
        self.delete_button.setIconSize(QSize(14, 14))
        self.delete_button.clicked.connect(self._delete)
        footer.addWidget(self.delete_button)
        footer.addStretch()
        edit_button = QPushButton("编辑")
        edit_button.setObjectName("secondaryButton")
        edit_button.setIcon(icon("fa6s.pen", "#52645f"))
        edit_button.setIconSize(QSize(13, 13))
        edit_button.clicked.connect(self._edit)
        close_button = QPushButton("关闭")
        close_button.setObjectName("primaryButton")
        close_button.setIcon(icon("fa6s.xmark", "#ffffff"))
        close_button.setIconSize(QSize(13, 13))
        close_button.clicked.connect(self.accept)
        footer.addWidget(edit_button)
        footer.addWidget(close_button)
        card_layout.addWidget(self.footer_surface)

        self._apply_detail_theme(default_detail_palette())
        self._load_content()
        enable_text_selection(self)
        self.card.setGeometry(self._target_card_rect())

    def _position_window(self) -> None:
        available = self._available_geometry
        card_width = min(1080, max(available.width() - 48, 320))
        card_height = min(830, max(available.height() - 48, 300))
        margin = self.SHADOW_MARGIN
        width = card_width + margin * 2
        height = card_height + margin * 2
        x = available.x() + (available.width() - width) // 2
        y = available.y() + (available.height() - height) // 2
        self.setGeometry(x, y, width, height)

    def _target_card_rect(self) -> QRect:
        margin = self.SHADOW_MARGIN
        return self.rect().adjusted(margin, margin, -margin, -margin)

    def _source_card_rect(self) -> QRect:
        if self._source_rect_global is not None:
            rect = QRect(self._source_rect_global)
            rect.translate(-self.geometry().topLeft())
            return rect
        target = self._target_card_rect()
        dx = int(target.width() * 0.32)
        dy = int(target.height() * 0.30)
        return target.adjusted(dx, dy, -dx, -dy).translated(0, 70)

    def showEvent(self, event: object) -> None:
        super().showEvent(event)
        if self._entered:
            return
        self._entered = True
        target = self._target_card_rect()
        self.card.setGeometry(target)
        self.card.hide()
        pixmap = safe_grab(self.card)
        if pixmap.isNull():
            pixmap = self._source_pixmap
        self._motion = MotionSnapshot(pixmap, 22, self)
        self._motion.setGeometry(self._source_card_rect())
        self._motion.show()
        self._motion.raise_()
        QTimer.singleShot(0, self._animate_in)

    def _animate_in(self) -> None:
        if self._motion is None or self._closing:
            return
        target = self._target_card_rect()
        self._run_card_animation(
            self._motion,
            self._motion.geometry(),
            target,
            320,
            QEasingCurve.Type.OutCubic,
            self._finish_enter,
        )

    def _finish_enter(self) -> None:
        target = self._target_card_rect()
        if self._motion is not None:
            self._motion.hide()
        self.card.setGeometry(target)
        self.card.show()
        self.card.raise_()

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        if not self._animating and not self._closing and self.card.isVisible():
            self.card.setGeometry(self._target_card_rect())

    def _run_card_animation(
        self,
        widget: QWidget,
        start: QRect,
        end: QRect,
        duration: int,
        easing: QEasingCurve.Type,
        finished: object | None = None,
    ) -> None:
        self._animation_callback = None
        self._motion_animation.stop()
        self._motion_animation.setTargetObject(widget)
        self._motion_animation.setPropertyName(QByteArray(b"geometry"))
        self._motion_animation.setDuration(duration)
        self._motion_animation.setStartValue(start)
        self._motion_animation.setEndValue(end)
        self._motion_animation.setEasingCurve(easing)
        self._animating = True
        self._animation_callback = finished
        self._motion_animation.start()

    def _on_animation_finished(self) -> None:
        callback = self._animation_callback
        self._animation_callback = None
        self._animating = False
        if callable(callback):
            QTimer.singleShot(0, callback)

    def accept(self) -> None:
        self._close_animated("accept")

    def reject(self) -> None:
        self._close_animated("reject")

    def _close_animated(self, result: str = "reject") -> None:
        if self._closing:
            return
        self._closing = True
        if not self.isVisible():
            self._finish_dialog(result)
            return
        self._animation_callback = None
        self._motion_animation.stop()
        self._animating = False

        if self.card.isVisible():
            pixmap = safe_grab(self.card)
            current = self.card.geometry()
            self.card.hide()
        elif self._motion is not None:
            pixmap = self._motion.pixmap()
            current = self._motion.geometry()
        else:
            self._finish_dialog(result)
            return

        if self._motion is None:
            self._motion = MotionSnapshot(pixmap, 22, self)
        else:
            self._motion.set_pixmap(pixmap)
        self._motion.setGeometry(current)
        self._motion.show()
        self._motion.raise_()
        target = self._source_card_rect()
        self._run_card_animation(
            self._motion,
            current,
            target,
            260,
            QEasingCurve.Type.InCubic,
            lambda: self._finish_dialog(result),
        )

    def _finish_dialog(self, result: str) -> None:
        if self._finished:
            return
        self._finished = True
        if self._motion is not None:
            self._motion.hide()
        if result == "accept":
            QDialog.accept(self)
        else:
            QDialog.reject(self)

    def mousePressEvent(self, event: object) -> None:
        active_rect = (
            self._motion.geometry()
            if self._motion is not None and self._motion.isVisible()
            else self.card.geometry()
        )
        if not active_rect.contains(event.position().toPoint()):
            self.reject()

    def keyPressEvent(self, event: object) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event: object) -> None:
        if self._finished:
            event.accept()
            return
        event.ignore()
        self.reject()

    @staticmethod
    def _clear_layout(layout: object) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            child_layout = item.layout()
            if widget is not None:
                widget.deleteLater()
            elif child_layout is not None:
                DetailDialog._clear_layout(child_layout)

    def _load_content(self) -> None:
        self.detail = self.repository.get_detail(self.subject_id)
        self._clear_layout(self.content_layout)
        self._tag_labels = []
        if self.detail is None:
            label = QLabel("这个作品已经不存在")
            label.setObjectName("emptyTitle")
            self.content_layout.addWidget(label)
            self.content_layout.addStretch()
            return

        detail = self.detail
        subject = detail.subject
        record = detail.record
        display_title = display_work_title(subject.name, subject.name_cn)

        hero = QHBoxLayout()
        hero.setSpacing(26)
        poster = PosterLabel(display_title, self, cover=False, clickable=True)
        poster.setFixedSize(self._poster_size_for(QSize(91, 128)))
        poster.setToolTip("查看大图")
        poster.clicked.connect(self._show_image)
        self._poster = poster
        hero.addWidget(poster, 0, Qt.AlignmentFlag.AlignTop)
        self.loader.load(
            resolve_image_source(subject.image_url, subject.image_url_local),
            QSize(
                self.POSTER_MAX_WIDTH * self.PIXEL_RATIO,
                self.POSTER_MAX_HEIGHT * self.PIXEL_RATIO,
            ),
            lambda pixmap: self._apply_poster_image(poster, pixmap),
            cover=True,
        )

        info = QVBoxLayout()
        info.setSpacing(10)
        title = QLabel(display_title)
        title.setObjectName("detailTitle")
        title.setWordWrap(True)
        title.setTextFormat(Qt.TextFormat.RichText)
        title.setText(spaced_text_html(display_title, 128))
        info.addWidget(title)

        badges = QHBoxLayout()
        badges.setSpacing(8)
        status_badge = QLabel(
            watched_status_label(record.watched_status_code) or "未设置"
        )
        status_badge.setObjectName("statusBadge")
        badges.addWidget(status_badge)
        type_badge = QLabel(
            subject_type_label(subject.subject_type_code) or "未分类"
        )
        type_badge.setObjectName("softBadge")
        badges.addWidget(type_badge)
        score_text = (
            f"评分 {subject.score:.2f}" if subject.score >= 0 else "暂无评分"
        )
        score_badge = QLabel(score_text)
        score_badge.setObjectName("softBadge")
        badges.addWidget(score_badge)
        rate_text = (
            f"我的评分 {record.rate:.2f}"
            if record.rate >= 0
            else "尚未评分"
        )
        rate_badge = QLabel(rate_text)
        rate_badge.setObjectName("softBadge")
        badges.addWidget(rate_badge)
        badges.addStretch()
        info.addLayout(badges)

        progress_text = QLabel()
        if record.ep_status >= 0:
            total = (
                str(subject.total_episodes)
                if subject.total_episodes >= 0
                else "未知"
            )
            progress_text.setText(f"已完成 {record.ep_status} 集 / 共 {total} 集")
        else:
            progress_text.setText("尚未记录观看进度")
        progress_text.setObjectName("mutedLabel")
        info.addWidget(progress_text)

        progress = QProgressBar()
        progress.setTextVisible(False)
        progress.setRange(0, max(subject.total_episodes, 1))
        if subject.total_episodes > 0 and record.ep_status >= 0:
            progress.setValue(
                min(record.ep_status, subject.total_episodes)
            )
        else:
            progress.setValue(0)
        info.addWidget(progress)

        if subject.air_date.strip():
            date_label = QLabel(f"放送日期  {subject.air_date.strip()}")
            date_label.setObjectName("mutedLabel")
            info.addWidget(date_label)

        overview_title = QLabel("概述")
        overview_title.setObjectName("sectionTitle")
        info.addWidget(overview_title)
        summary_panel = QFrame()
        summary_panel.setObjectName("summaryPanel")
        summary_layout = QVBoxLayout(summary_panel)
        summary_layout.setContentsMargins(18, 15, 18, 15)
        summary_text = QLabel(subject.summary.strip() or "暂无概述")
        summary_text.setObjectName("summaryText")
        summary_text.setWordWrap(True)
        summary_text.setTextFormat(Qt.TextFormat.RichText)
        summary_text.setText(
            spaced_text_html(subject.summary.strip() or "暂无概述", 168)
        )
        summary_text.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        )
        summary_layout.addWidget(summary_text)
        info.addWidget(summary_panel)

        if record.comment.strip():
            comment_title = QLabel("个人备注")
            comment_title.setObjectName("sectionTitle")
            info.addWidget(comment_title)
            comment = QLabel(record.comment.strip())
            comment.setWordWrap(True)
            comment.setTextFormat(Qt.TextFormat.RichText)
            comment.setText(
                spaced_text_html(record.comment.strip(), 155)
            )
            info.addWidget(comment)
        info.addStretch()
        hero.addLayout(info, 1)
        self.content_layout.addLayout(hero)

        self.content_layout.addWidget(_divider())
        tags_heading = QHBoxLayout()
        tags_title = QLabel("标签")
        tags_title.setObjectName("sectionTitle")
        tags_heading.addWidget(tags_title)
        tags_heading.addStretch()
        self.content_layout.addLayout(tags_heading)

        if detail.tags:
            tags_host = FlowCanvas(
                horizontal_spacing=8,
                vertical_spacing=7,
            )
            for tag in detail.tags:
                chip = tag_chip_label(
                    tag.name,
                    tag.reference_count,
                    accent=self._palette.accent.name(),
                    muted=self._palette.muted.name(),
                )
                chip.setToolTip(f"共 {tag.reference_count} 部作品使用此标签")
                tags_host.flow_layout.addWidget(chip)
                self._tag_labels.append(
                    (chip, tag.name, tag.reference_count)
                )
            tags_host.update_content_height(900)
            self.content_layout.addWidget(tags_host)
        else:
            empty_tags = QLabel("暂无标签")
            empty_tags.setObjectName("mutedLabel")
            self.content_layout.addWidget(empty_tags)

        self.content_layout.addWidget(_divider())
        people = QHBoxLayout()
        people.setSpacing(26)
        infobox_staff = parse_staff_infobox(subject.base_subject_staff)
        if infobox_staff:
            people.addWidget(
                self._staff_infobox_section("Staff", infobox_staff),
                1,
            )
        else:
            people.addWidget(self._people_section("Staff", detail.staff), 1)
        people.addWidget(self._people_section("Cast", detail.cast), 1)
        self.content_layout.addLayout(people)
        self.content_layout.addStretch()

    def _staff_infobox_section(
        self,
        title: str,
        entries: list[tuple[str, str]],
    ) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        label = QLabel(title)
        label.setObjectName("sectionTitle")
        layout.addWidget(label)
        if not entries:
            empty = QLabel("暂无数据")
            empty.setObjectName("mutedLabel")
            layout.addWidget(empty)
            return panel

        for key, value in entries:
            row = QFrame()
            row.setObjectName("peopleRow")
            row_layout = QVBoxLayout(row)
            row_layout.setContentsMargins(12, 9, 12, 9)
            text = f"{key}：{value}" if key else f"：{value}"
            item_label = QLabel(text)
            item_label.setObjectName("staffInfoLabel")
            item_label.setWordWrap(True)
            row_layout.addWidget(item_label)
            layout.addWidget(row)
        return panel

    def _people_section(self, title: str, items: list[object]) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        label = QLabel(title)
        label.setObjectName("sectionTitle")
        layout.addWidget(label)
        if not items:
            empty = QLabel("暂无数据")
            empty.setObjectName("mutedLabel")
            layout.addWidget(empty)
            return panel

        for item in items:
            row = QFrame()
            row.setObjectName("peopleRow")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(12, 9, 12, 9)
            if title == "Staff":
                left_text = item.role.strip() or "未填写职务"
                right_text = item.name.strip() or "未填写姓名"
            else:
                left_text = item.character_name.strip() or "未填写角色"
                right_text = item.actor_name.strip() or "未公布"
            left = QLabel(left_text)
            left.setObjectName("peopleRole")
            right = QLabel(right_text)
            right.setObjectName("peopleName")
            right.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            right.setWordWrap(True)
            row_layout.addWidget(left)
            row_layout.addStretch()
            row_layout.addWidget(right, 1)
            layout.addWidget(row)
        return panel

    def _apply_poster_image(
        self, poster: PosterLabel, pixmap: object | None
    ) -> None:
        poster.set_pixmap(pixmap)
        if pixmap is not None and not pixmap.isNull():
            poster.setFixedSize(
                self._poster_size_for(QSize(pixmap.width(), pixmap.height()))
            )
            self._apply_detail_theme(palette_from_pixmap(pixmap))
            if (
                not self._closing
                and self._motion is not None
                and self._motion.isVisible()
                and not self.card.isVisible()
            ):
                self._motion.set_pixmap(safe_grab(self.card))

    @classmethod
    def _poster_size_for(cls, source_size: QSize) -> QSize:
        if source_size.width() <= 0 or source_size.height() <= 0:
            return QSize(
                round(cls.POSTER_MAX_HEIGHT * 91 / 128),
                cls.POSTER_MAX_HEIGHT,
            )
        source_ratio = source_size.width() / source_size.height()
        max_ratio = cls.POSTER_MAX_WIDTH / cls.POSTER_MAX_HEIGHT
        if source_ratio >= max_ratio:
            width = cls.POSTER_MAX_WIDTH
            height = max(round(width / source_ratio), 1)
        else:
            height = cls.POSTER_MAX_HEIGHT
            width = max(round(height * source_ratio), 1)
        return QSize(width, height)

    def _apply_detail_theme(self, palette: DetailPalette) -> None:
        self._palette = palette
        self.setStyleSheet(detail_stylesheet(palette))
        for label, name, count in self._tag_labels:
            label.setText(
                tag_chip_html(
                    name,
                    count,
                    accent=palette.accent.name(),
                    muted=palette.muted.name(),
                )
            )

    def _show_image(self) -> None:
        if self.detail is None:
            return
        subject = self.detail.subject
        title = display_work_title(subject.name, subject.name_cn)
        source_rect = None
        source_pixmap = None
        if self._poster is not None:
            origin = self._poster.mapToGlobal(QPoint(0, 0))
            source_rect = QRect(origin, self._poster.size())
            source_pixmap = safe_grab(self._poster)
        FullImageDialog(
            self.loader,
            resolve_image_source(subject.image_url, subject.image_url_local),
            title,
            self,
            source_rect=source_rect,
            source_pixmap=source_pixmap,
        ).exec()

    def _edit(self) -> None:
        if self.detail is None:
            return
        editor = WorkEditorDialog(
            self.repository,
            default_status_code=self.detail.record.watched_status_code,
            detail=self.detail,
            parent=self,
        )
        if editor.exec() == QDialog.DialogCode.Accepted and editor.result_data:
            try:
                self.repository.update_work(
                    self.subject_id, editor.result_data
                )
            except Exception as error:
                logger.exception("编辑作品失败：subject_id=%s", self.subject_id)
                show_message(self, "保存失败", str(error), "error")
                return
            self.data_changed = True
            self.accept()

    def _delete(self) -> None:
        if self.detail is None:
            return
        subject = self.detail.subject
        title = display_work_title(subject.name, subject.name_cn)
        confirmed = ask_confirmation(
            self,
            "删除作品",
            f"确定删除「{title}」吗？相关观看记录、标签关系和演职员数据也会删除。",
            "删除",
        )
        if not confirmed:
            return
        self.repository.delete_work(self.subject_id)
        self.data_changed = True
        self.accept()
