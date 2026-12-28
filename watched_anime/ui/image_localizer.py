from __future__ import annotations

import logging
import os
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkReply,
    QNetworkRequest,
)

from watched_anime.constants import APP_USER_AGENT
from watched_anime.image_localization import (
    DOWNLOAD_TIMEOUT_SECONDS,
    image_target,
)


logger = logging.getLogger(__name__)


class ImageLocalizer(QObject):
    succeeded = Signal("qint64", str, str)
    failed = Signal("qint64", str, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._manager = QNetworkAccessManager(self)
        self._replies: dict[
            QNetworkReply,
            tuple[int, str, Path, str],
        ] = {}

    def localize(
        self,
        subject_id: int,
        name: str,
        image_url: str,
    ) -> None:
        url = image_url.strip()
        if not url:
            self.failed.emit(subject_id, url, "图片 URL 不能为空")
            return

        target, relative = image_target(subject_id, name, url)
        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(DOWNLOAD_TIMEOUT_SECONDS * 1000)
        request.setRawHeader(
            b"User-Agent", APP_USER_AGENT.encode("ascii")
        )
        reply = self._manager.get(request)
        self._replies[reply] = (
            subject_id,
            relative,
            target,
            url,
        )
        reply.finished.connect(self._on_reply_finished)
        logger.info(
            "开始本地化作品图片：subject_id=%s, target=%s, url=%s",
            subject_id,
            relative,
            url,
        )

    def cancel_all(self) -> None:
        replies = list(self._replies)
        self._replies.clear()
        for reply in replies:
            reply.abort()
            reply.deleteLater()

    def _on_reply_finished(self) -> None:
        sender = self.sender()
        if not isinstance(sender, QNetworkReply):
            return
        metadata = self._replies.pop(sender, None)
        if metadata is None:
            sender.deleteLater()
            return

        subject_id, relative, target, image_url = metadata
        network_error = sender.error()
        error_text = sender.errorString()
        status_code = sender.attribute(
            QNetworkRequest.Attribute.HttpStatusCodeAttribute
        )
        payload = bytes(sender.readAll())
        sender.deleteLater()

        if network_error != QNetworkReply.NetworkError.NoError:
            if status_code is not None and int(status_code) >= 400:
                message = (
                    f"图片下载失败：HTTP {int(status_code)}；{error_text}"
                )
            else:
                message = f"图片下载失败：{error_text}"
            self._emit_failed(subject_id, image_url, message)
            return
        if not payload:
            self._emit_failed(subject_id, image_url, "图片下载结果为空")
            return

        temporary = target.with_name(target.name + ".part")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_bytes(payload)
            os.replace(temporary, target)
        except OSError as error:
            temporary.unlink(missing_ok=True)
            logger.exception(
                "保存本地图片失败：subject_id=%s, target=%s",
                subject_id,
                target,
            )
            self.failed.emit(subject_id, image_url, str(error))
            return

        logger.info(
            "作品图片本地化成功：subject_id=%s, target=%s",
            subject_id,
            relative,
        )
        self.succeeded.emit(subject_id, image_url, relative)

    def _emit_failed(
        self,
        subject_id: int,
        image_url: str,
        message: str,
    ) -> None:
        logger.warning(
            "作品图片本地化失败：subject_id=%s, url=%s, reason=%s",
            subject_id,
            image_url,
            message,
        )
        self.failed.emit(subject_id, image_url, message)
