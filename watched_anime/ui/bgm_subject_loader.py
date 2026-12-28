from __future__ import annotations

import json
import logging
import time

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkReply,
    QNetworkRequest,
)

from watched_anime.bgm_subject import (
    BGM_API_BASE,
    BGM_SUBJECT_TIMEOUT_MS,
    BGM_USER_AGENT,
    parse_bgm_subject_payload,
)


logger = logging.getLogger(__name__)


class BgmSubjectAsyncLoader(QObject):
    succeeded = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._manager = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None
        self._subject_id: int | None = None
        self._path = ""
        self._started_at = 0.0

    @property
    def is_loading(self) -> bool:
        return self._reply is not None

    def fetch(self, subject_id: int) -> None:
        if subject_id <= 0:
            raise ValueError("BGM 条目 ID 需要为正整数")

        self.cancel()
        self._subject_id = subject_id
        self._path = f"/v0/subjects/{subject_id}"
        self._started_at = time.monotonic()

        request = QNetworkRequest(QUrl(f"{BGM_API_BASE}{self._path}"))
        request.setRawHeader(b"Accept", b"application/json")
        request.setRawHeader(b"User-Agent", BGM_USER_AGENT.encode("utf-8"))
        request.setTransferTimeout(BGM_SUBJECT_TIMEOUT_MS)
        reply = self._manager.get(request)
        self._reply = reply
        reply.finished.connect(self._on_reply_finished)
        logger.info(
            "BGM 条目请求开始：method=GET, path=%s, timeout=%ss",
            self._path,
            BGM_SUBJECT_TIMEOUT_MS // 1000,
        )

    def cancel(self) -> None:
        reply = self._reply
        self._reply = None
        self._subject_id = None
        if reply is None:
            return
        reply.abort()
        reply.deleteLater()

    def _on_reply_finished(self) -> None:
        sender = self.sender()
        if not isinstance(sender, QNetworkReply) or sender is not self._reply:
            return

        reply = sender
        subject_id = self._subject_id or 0
        self._reply = None
        self._subject_id = None
        status_code = reply.attribute(
            QNetworkRequest.Attribute.HttpStatusCodeAttribute
        )
        network_error = reply.error()
        error_text = reply.errorString()
        raw = bytes(reply.readAll())
        reply.deleteLater()

        endpoint = f"GET {self._path}"
        elapsed_ms = (time.monotonic() - self._started_at) * 1000
        status = int(status_code) if status_code is not None else None

        if network_error == QNetworkReply.NetworkError.TimeoutError:
            logger.error(
                "BGM 条目请求超时：method=GET, path=%s, timeout=%ss, "
                "elapsed_ms=%.1f",
                self._path,
                BGM_SUBJECT_TIMEOUT_MS // 1000,
                elapsed_ms,
            )
            self.failed.emit(
                subject_id,
                f"BGM 接口请求超时：{endpoint}"
                f"（{BGM_SUBJECT_TIMEOUT_MS // 1000} 秒）",
            )
            return

        if status is not None and status >= 400:
            detail = self._response_detail(raw)
            suffix = f"；响应：{detail}" if detail else ""
            logger.error(
                "BGM 条目请求失败：method=GET, path=%s, status=%s, "
                "elapsed_ms=%.1f",
                self._path,
                status,
                elapsed_ms,
            )
            self.failed.emit(
                subject_id,
                f"BGM 接口返回 HTTP {status}：{endpoint}{suffix}",
            )
            return

        if network_error != QNetworkReply.NetworkError.NoError:
            logger.error(
                "BGM 条目请求连接失败：method=GET, path=%s, elapsed_ms=%.1f, "
                "reason=%s",
                self._path,
                elapsed_ms,
                error_text,
            )
            self.failed.emit(
                subject_id,
                f"BGM 接口连接失败：{endpoint}；{error_text}",
            )
            return

        try:
            payload = json.loads(raw.decode("utf-8"))
            result = parse_bgm_subject_payload(subject_id, payload)
        except (UnicodeError, json.JSONDecodeError) as error:
            logger.error(
                "BGM 条目响应 JSON 无法解析：method=GET, path=%s, status=%s",
                self._path,
                status,
            )
            self.failed.emit(
                subject_id,
                f"BGM 条目接口返回的 JSON 无法解析：{endpoint}",
            )
            return
        except ValueError as error:
            logger.error(
                "BGM 条目响应格式不正确：method=GET, path=%s, status=%s, "
                "error=%s",
                self._path,
                status,
                error,
            )
            self.failed.emit(subject_id, f"{error}：{endpoint}")
            return

        logger.info(
            "BGM 条目请求成功：method=GET, path=%s, status=%s, elapsed_ms=%.1f",
            self._path,
            status,
            elapsed_ms,
        )
        self.succeeded.emit(subject_id, result)

    @staticmethod
    def _response_detail(raw: bytes) -> str:
        if not raw:
            return ""
        body = raw.decode("utf-8", errors="replace")
        try:
            payload = json.loads(body) if body else {}
        except ValueError:
            return body[:200]
        if isinstance(payload, dict):
            return str(
                payload.get("description")
                or payload.get("title")
                or body[:200]
            )
        return body[:200]
