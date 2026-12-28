from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import QEvent, QEventLoop, QPoint, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QDialog, QWidget


_ACTIVE_DIALOGS: list[QWidget] = []


class OutsideClickCloseMixin:
    _outside_click_enabled = False
    _outside_click_widget: QWidget | None = None
    _outside_click_timer: QTimer | None = None
    _left_button_was_down = False

    def setModal(self, modal: bool) -> None:
        del modal
        QDialog.setModal(self, False)

    def exec(self) -> int:
        loop = QEventLoop(self)
        self.finished.connect(loop.quit)
        self.setModal(False)
        _ACTIVE_DIALOGS.append(self)
        self.show()
        self.raise_()
        self.activateWindow()
        loop.exec()
        if self in _ACTIVE_DIALOGS:
            _ACTIVE_DIALOGS.remove(self)
        return int(self.result())

    def _is_current_dialog(self) -> bool:
        if _ACTIVE_DIALOGS and _ACTIVE_DIALOGS[-1] is not self:
            return False
        active_modal = QApplication.activeModalWidget()
        return active_modal is None or active_modal is self

    def enable_outside_click_close(self) -> None:
        app = QApplication.instance()
        if app is None or self._outside_click_enabled:
            return
        app.installEventFilter(self)
        self._outside_click_enabled = True
        if sys.platform == "win32":
            if self._outside_click_timer is None:
                timer = QTimer(self)
                timer.setInterval(25)
                timer.timeout.connect(self._poll_mouse_button)
                self._outside_click_timer = timer
            self._left_button_was_down = self._is_left_button_down()
            self._outside_click_timer.start()

    def disable_outside_click_close(self) -> None:
        if not self._outside_click_enabled:
            return
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        self._outside_click_enabled = False
        if self._outside_click_timer is not None:
            self._outside_click_timer.stop()

    def hideEvent(self, event: object) -> None:
        self.disable_outside_click_close()
        super().hideEvent(event)

    def showEvent(self, event: object) -> None:
        self.enable_outside_click_close()
        super().showEvent(event)

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        if (
            self._outside_click_enabled
            and self.isVisible()
            and event.type()
            in (
                QEvent.Type.MouseButtonPress,
                QEvent.Type.NonClientAreaMouseButtonPress,
            )
        ):
            if not self._is_current_dialog():
                return False
            if QApplication.activePopupWidget() is not None:
                return False
            if (
                isinstance(watched, QWidget)
                and watched is not self
                and self.isAncestorOf(watched)
            ):
                return False
            point = self._event_global_point(event)
            if point is not None and not self._contains_global_point(point):
                self.reject()
                return True
        return super().eventFilter(watched, event)

    def _contains_global_point(self, point: QPoint) -> bool:
        widget = getattr(self, "_outside_click_widget", None)
        if isinstance(widget, QWidget) and widget.isVisible():
            origin = widget.mapToGlobal(QPoint(0, 0))
            return widget.rect().translated(origin).contains(point)
        return self.frameGeometry().contains(point)

    def _poll_mouse_button(self) -> None:
        if not self._outside_click_enabled or not self.isVisible():
            return
        down = self._is_left_button_down()
        pressed = down and not self._left_button_was_down
        self._left_button_was_down = down
        if not pressed:
            return
        if not self._is_current_dialog():
            return
        if QApplication.activePopupWidget() is not None:
            return
        if not self._contains_global_point(QCursor.pos()):
            self.disable_outside_click_close()
            self.reject()

    @staticmethod
    def _is_left_button_down() -> bool:
        try:
            return bool(
                ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000
            )
        except (AttributeError, OSError):
            return False

    @staticmethod
    def _event_global_point(event: QEvent) -> QPoint | None:
        global_position = getattr(event, "globalPosition", None)
        if callable(global_position):
            return global_position().toPoint()
        global_pos = getattr(event, "globalPos", None)
        if callable(global_pos):
            return global_pos()
        return None
