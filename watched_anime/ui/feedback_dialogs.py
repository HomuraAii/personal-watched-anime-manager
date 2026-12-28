from __future__ import annotations

from PySide6.QtCore import (
    QDate,
    QEvent,
    QPoint,
    QRegularExpression,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from watched_anime.ui.dialog_behavior import OutsideClickCloseMixin
from watched_anime.ui.icons import icon
from watched_anime.ui.widgets import StyledComboBox, enable_text_selection


class _CompactDialog(OutsideClickCloseMixin, QDialog):
    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        icon_name: str,
        accent: str,
        width: int = 420,
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog,
        )
        self.setModal(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setObjectName("compactDialog")
        self._width = width
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)

        self.card = QFrame()
        self.card.setObjectName("compactDialogCard")
        self._outside_click_widget = self.card
        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(38)
        shadow.setOffset(0, 12)
        shadow.setColor(QColor(10, 25, 22, 95))
        self.card.setGraphicsEffect(shadow)
        outer.addWidget(self.card)

        self.body_layout = QVBoxLayout(self.card)
        self.body_layout.setContentsMargins(22, 18, 22, 20)
        self.body_layout.setSpacing(14)

        header_host = QWidget()
        header = QHBoxLayout(header_host)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        mark = QLabel()
        mark.setObjectName("compactDialogIcon")
        mark.setFixedSize(34, 34)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setStyleSheet(
            f"background: {accent}; border-radius: 10px;"
        )
        mark.setPixmap(icon(icon_name, "#ffffff").pixmap(QSize(15, 15)))
        header.addWidget(mark)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("compactDialogTitle")
        header.addWidget(self.title_label)
        header.addStretch()
        close_button = QPushButton()
        close_button.setObjectName("iconButton")
        close_button.setIcon(icon("fa6s.xmark", "#5b6d68"))
        close_button.setIconSize(QSize(12, 12))
        close_button.setFixedSize(32, 32)
        close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        close_button.clicked.connect(self.reject)
        header.addWidget(close_button)
        self.body_layout.addWidget(header_host)
        self._drag_sources = {header_host, self.title_label}
        header_host.installEventFilter(self)
        self.title_label.installEventFilter(self)
        self.enable_outside_click_close()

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

    def finish_layout(self) -> None:
        enable_text_selection(self)
        self.setFixedWidth(self._width + 28)
        self.adjustSize()
        parent = self.parentWidget()
        if parent is not None:
            origin = parent.window().frameGeometry().center()
            self.move(
                origin.x() - self.width() // 2,
                origin.y() - self.height() // 2,
            )


class MessageDialog(_CompactDialog):
    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        message: str,
        kind: str = "info",
    ) -> None:
        styles = {
            "info": ("fa6s.circle-info", "#24766d"),
            "warning": ("fa6s.triangle-exclamation", "#b7791f"),
            "error": ("fa6s.circle-xmark", "#b44736"),
        }
        icon_name, accent = styles.get(kind, styles["info"])
        super().__init__(parent, title, icon_name, accent, width=430)
        self.body_layout.addWidget(self._message_label(message))
        footer = QHBoxLayout()
        footer.addStretch()
        button = QPushButton("知道了")
        button.setObjectName("primaryButton")
        button.setIcon(icon("fa6s.check", "#ffffff"))
        button.setIconSize(QSize(13, 13))
        button.clicked.connect(self.accept)
        footer.addWidget(button)
        self.body_layout.addLayout(footer)
        self.finish_layout()

    @staticmethod
    def _message_label(message: str) -> QLabel:
        label = QLabel(message)
        label.setObjectName("compactDialogMessage")
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        return label


class ConfirmDialog(_CompactDialog):
    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        message: str,
        confirm_text: str = "确定",
    ) -> None:
        super().__init__(
            parent,
            title,
            "fa6s.circle-question",
            "#b44736",
            width=440,
        )
        label = QLabel(message)
        label.setObjectName("compactDialogMessage")
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        self.body_layout.addWidget(label)
        footer = QHBoxLayout()
        footer.addStretch()
        cancel_button = QPushButton("取消")
        cancel_button.setObjectName("secondaryButton")
        cancel_button.clicked.connect(self.reject)
        confirm_button = QPushButton(confirm_text)
        confirm_button.setObjectName("dangerButton")
        confirm_button.clicked.connect(self.accept)
        footer.addWidget(cancel_button)
        footer.addWidget(confirm_button)
        self.body_layout.addLayout(footer)
        self.finish_layout()


class TagNameDialog(_CompactDialog):
    def __init__(
        self,
        parent: QWidget | None,
        title: str = "新建标签",
        label: str = "输入新标签名称",
    ) -> None:
        super().__init__(
            parent,
            title,
            "fa6s.tag",
            "#24766d",
            width=390,
        )
        hint = QLabel(label)
        hint.setObjectName("compactDialogHint")
        self.body_layout.addWidget(hint)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("标签名称")
        self.name_edit.setClearButtonEnabled(True)
        self.name_edit.returnPressed.connect(self._accept_name)
        self.body_layout.addWidget(self.name_edit)
        footer = QHBoxLayout()
        footer.addStretch()
        cancel_button = QPushButton("取消")
        cancel_button.setObjectName("secondaryButton")
        cancel_button.clicked.connect(self.reject)
        confirm_button = QPushButton("新建")
        confirm_button.setObjectName("primaryButton")
        confirm_button.setIcon(icon("fa6s.plus", "#ffffff"))
        confirm_button.setIconSize(QSize(13, 13))
        confirm_button.clicked.connect(self._accept_name)
        footer.addWidget(cancel_button)
        footer.addWidget(confirm_button)
        self.body_layout.addLayout(footer)
        self.finish_layout()
        QTimer.singleShot(0, self.name_edit.setFocus)

    def _accept_name(self) -> None:
        if self.name_edit.text().strip():
            self.accept()
            return
        QTimer.singleShot(
            0,
            lambda: show_message(
                self,
                "无法新建标签",
                "标签名称不能为空。",
                "warning",
            ),
        )

    @classmethod
    def get_text(
        cls,
        parent: QWidget | None,
        title: str,
        label: str,
    ) -> tuple[str, bool]:
        dialog = cls(parent, title, label)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        return dialog.name_edit.text().strip(), accepted


class SeasonMonthDialog(_CompactDialog):
    def __init__(
        self,
        parent: QWidget | None,
        *,
        initial_year: int | None = None,
        initial_month: int | None = None,
    ) -> None:
        super().__init__(
            parent,
            "选择新番月份",
            "fa6s.calendar-days",
            "#24766d",
            width=410,
        )
        today = QDate.currentDate()
        year = initial_year if initial_year is not None else today.year()
        month = initial_month if initial_month is not None else today.month()

        hint = QLabel("同步月份")
        hint.setObjectName("compactDialogHint")
        self.body_layout.addWidget(hint)

        selector = QHBoxLayout()
        selector.setSpacing(8)
        default_year = year if 1000 <= year <= 9999 else today.year()
        self.year_edit = QLineEdit(str(default_year))
        self.year_edit.setObjectName("seasonYearEdit")
        self.year_edit.setValidator(
            QRegularExpressionValidator(
                QRegularExpression(r"[0-9]{0,4}"),
                self.year_edit,
            )
        )
        self.year_edit.setFixedWidth(80)
        self.year_edit.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        selector.addWidget(self.year_edit)

        year_unit = QLabel("年")
        year_unit.setObjectName("dateUnitLabel")
        selector.addWidget(year_unit)

        self.month_combo = StyledComboBox()
        for value in range(1, 13):
            self.month_combo.addItem(f"{value:02d}", value)
        month_index = self.month_combo.findData(
            month if 1 <= month <= 12 else today.month()
        )
        self.month_combo.setCurrentIndex(max(month_index, 0))
        self.month_combo.setProperty("compact", True)
        self.month_combo.setFixedWidth(80)
        selector.addWidget(self.month_combo)

        month_unit = QLabel("月")
        month_unit.setObjectName("dateUnitLabel")
        selector.addWidget(month_unit)
        selector.addStretch()
        self.body_layout.addLayout(selector)

        footer = QHBoxLayout()
        footer.addStretch()
        cancel_button = QPushButton("取消")
        cancel_button.setObjectName("secondaryButton")
        cancel_button.setIcon(icon("fa6s.xmark", "#52645f"))
        cancel_button.clicked.connect(self.reject)
        confirm_button = QPushButton("确认")
        confirm_button.setObjectName("primaryButton")
        confirm_button.setIcon(icon("fa6s.check", "#ffffff"))
        confirm_button.clicked.connect(self._accept_selection)
        footer.addWidget(cancel_button)
        footer.addWidget(confirm_button)
        self.body_layout.addLayout(footer)
        self.finish_layout()

    @property
    def selected_year(self) -> int:
        return int(self.year_edit.text())

    @property
    def selected_month(self) -> int:
        return int(self.month_combo.currentData())

    def _accept_selection(self) -> None:
        text = self.year_edit.text().strip()
        if (
            len(text) != 4
            or not text.isascii()
            or not text.isdigit()
            or int(text) < 1000
        ):
            show_message(
                self,
                "年份不正确",
                "请输入 4 位数字年份。",
                "warning",
            )
            self.year_edit.setFocus()
            self.year_edit.selectAll()
            return
        self.accept()


class UnmarkedCleanupDialog(_CompactDialog):
    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(
            parent,
            "清理未标记作品",
            "fa6s.trash-can",
            "#b44736",
            width=430,
        )
        self._months = 3

        hint = QLabel("清理多少个月前及以上的未标记作品")
        hint.setObjectName("compactDialogHint")
        hint.setWordWrap(True)
        self.body_layout.addWidget(hint)

        condition_row = QHBoxLayout()
        condition_row.setSpacing(8)
        self.months_edit = QLineEdit()
        self.months_edit.setPlaceholderText("默认 3")
        self.months_edit.setValidator(
            QRegularExpressionValidator(
                QRegularExpression(r"[0-9]{0,4}"),
                self.months_edit,
            )
        )
        self.months_edit.setFixedWidth(90)
        condition_row.addWidget(self.months_edit)
        unit = QLabel("个月")
        unit.setObjectName("dateUnitLabel")
        condition_row.addWidget(unit)
        condition_row.addStretch()
        self.body_layout.addLayout(condition_row)

        note = QLabel(
            "不填时默认清理 3 个月前及以上的未标记作品，"
            "作品及标签、staff 等关联数据会一并删除。"
        )
        note.setObjectName("compactDialogHint")
        note.setWordWrap(True)
        self.body_layout.addWidget(note)

        footer = QHBoxLayout()
        footer.addStretch()
        cancel_button = QPushButton("取消")
        cancel_button.setObjectName("secondaryButton")
        cancel_button.setIcon(icon("fa6s.xmark", "#52645f"))
        cancel_button.clicked.connect(self.reject)
        confirm_button = QPushButton("删除")
        confirm_button.setObjectName("dangerButton")
        confirm_button.setIcon(icon("fa6s.trash-can", "#b44736"))
        confirm_button.clicked.connect(self._accept_selection)
        footer.addWidget(cancel_button)
        footer.addWidget(confirm_button)
        self.body_layout.addLayout(footer)
        self.finish_layout()

    @property
    def months(self) -> int:
        return self._months

    def _accept_selection(self) -> None:
        text = self.months_edit.text().strip()
        if not text:
            self._months = 3
            self.accept()
            return
        if not text.isascii() or not text.isdigit() or int(text) < 1:
            show_message(
                self,
                "条件不正确",
                "清理月数需要为正整数，不填时默认 3 个月。",
                "warning",
            )
            self.months_edit.setFocus()
            self.months_edit.selectAll()
            return
        self._months = int(text)
        self.accept()


class StarRating(QWidget):
    ratingChanged = Signal(int)
    previewChanged = Signal(int)

    def __init__(self, initial_rate: int = -1, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rating = self._normalize(initial_rate)
        self._hover_rating = -1
        self._buttons: list[QToolButton] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        for score in range(1, 11):
            button = QToolButton()
            button.setObjectName("ratingStar")
            button.setFixedSize(27, 32)
            button.setIconSize(QSize(21, 21))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(f"{score} 分")
            button.setAccessibleName(f"{score} 分")
            button.installEventFilter(self)
            button.clicked.connect(
                lambda checked=False, value=score: self.set_rating(value)
            )
            layout.addWidget(button)
            self._buttons.append(button)
        self._update_stars()

    @property
    def rating(self) -> int:
        return self._rating

    @property
    def display_rating(self) -> int:
        return self._hover_rating if self._hover_rating > 0 else self._rating

    def set_rating(self, rating: int) -> None:
        normalized = self._normalize(rating)
        if normalized == self._rating:
            return
        self._rating = normalized
        self._update_stars()
        self.ratingChanged.emit(self._rating)

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Enter and watched in self._buttons:
            self._set_hover_rating(self._buttons.index(watched) + 1)
        return super().eventFilter(watched, event)

    def leaveEvent(self, event: QEvent) -> None:
        self._set_hover_rating(-1)
        super().leaveEvent(event)

    def _set_hover_rating(self, rating: int) -> None:
        if rating == self._hover_rating:
            return
        self._hover_rating = rating
        self._update_stars()
        self.previewChanged.emit(self.display_rating)

    def _update_stars(self) -> None:
        display_rating = self.display_rating
        for score, button in enumerate(self._buttons, start=1):
            active = score <= display_rating
            button.setIcon(
                icon(
                    "fa6s.star",
                    "#e5a62f" if active else "#bdc9c4",
                )
            )

    @staticmethod
    def _normalize(rating: int) -> int:
        return rating if 1 <= rating <= 10 else -1


class WatchedResultDialog(_CompactDialog):
    def __init__(
        self,
        parent: QWidget | None,
        work_title: str,
        *,
        initial_rate: int = -1,
        initial_comment: str = "",
    ) -> None:
        super().__init__(
            parent,
            "标记为看过",
            "fa6s.circle-check",
            "#24766d",
            width=440,
        )
        title = QLabel(work_title)
        title.setObjectName("compactDialogMessage")
        title.setWordWrap(True)
        self.body_layout.addWidget(title)

        rating_header = QHBoxLayout()
        rating_label = QLabel("评分")
        rating_label.setObjectName("compactDialogHint")
        rating_header.addWidget(rating_label)
        rating_header.addStretch()
        self.rating_value_label = QLabel()
        self.rating_value_label.setObjectName("ratingValue")
        rating_header.addWidget(self.rating_value_label)
        self.body_layout.addLayout(rating_header)

        rating_row = QHBoxLayout()
        rating_row.setSpacing(6)
        self.rating_stars = StarRating(initial_rate)
        self.rating_stars.ratingChanged.connect(self._refresh_rating_status)
        self.rating_stars.previewChanged.connect(self._refresh_rating_status)
        rating_row.addWidget(self.rating_stars)
        self.clear_rating_button = QToolButton()
        self.clear_rating_button.setObjectName("clearRatingButton")
        self.clear_rating_button.setIcon(icon("fa6s.xmark", "#72837e"))
        self.clear_rating_button.setIconSize(QSize(12, 12))
        self.clear_rating_button.setFixedSize(28, 28)
        self.clear_rating_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_rating_button.setToolTip("清除评分")
        self.clear_rating_button.clicked.connect(
            lambda: self.rating_stars.set_rating(-1)
        )
        rating_row.addWidget(self.clear_rating_button)
        rating_row.addStretch()
        self.body_layout.addLayout(rating_row)
        self._refresh_rating_status()

        comment_label = QLabel("评论")
        comment_label.setObjectName("compactDialogHint")
        self.body_layout.addWidget(comment_label)
        self.comment_edit = QPlainTextEdit()
        self.comment_edit.setPlainText(initial_comment)
        self.comment_edit.setFixedHeight(110)
        self.comment_edit.setTabChangesFocus(True)
        self.body_layout.addWidget(self.comment_edit)

        footer = QHBoxLayout()
        footer.addStretch()
        cancel_button = QPushButton("取消")
        cancel_button.setObjectName("secondaryButton")
        cancel_button.setIcon(icon("fa6s.xmark", "#52645f"))
        cancel_button.clicked.connect(self.reject)
        confirm_button = QPushButton("确认")
        confirm_button.setObjectName("primaryButton")
        confirm_button.setIcon(icon("fa6s.check", "#ffffff"))
        confirm_button.clicked.connect(self.accept)
        footer.addWidget(cancel_button)
        footer.addWidget(confirm_button)
        self.body_layout.addLayout(footer)
        self.finish_layout()

    @property
    def rate(self) -> int | None:
        value = self.rating_stars.rating
        return value if value > 0 else None

    @property
    def draft(self) -> tuple[int, str]:
        rate = self.rate
        return rate if rate is not None else -1, self.comment_edit.toPlainText()

    @property
    def comment(self) -> str:
        return self.comment_edit.toPlainText().strip()

    def _refresh_rating_status(self, _score: int = 0) -> None:
        display_rating = self.rating_stars.display_rating
        self.rating_value_label.setText(
            f"{display_rating} 分" if display_rating > 0 else "未评分"
        )
        self.clear_rating_button.setEnabled(self.rating_stars.rating > 0)


def show_message(
    parent: QWidget | None,
    title: str,
    message: str,
    kind: str = "info",
) -> None:
    MessageDialog(parent, title, message, kind).exec()


def ask_confirmation(
    parent: QWidget | None,
    title: str,
    message: str,
    confirm_text: str = "确定",
) -> bool:
    return (
        ConfirmDialog(
            parent,
            title,
            message,
            confirm_text,
        ).exec()
        == QDialog.DialogCode.Accepted
    )
