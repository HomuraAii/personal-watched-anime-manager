from __future__ import annotations

import hashlib
import logging
import os
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import (
    QObject,
    QRunnable,
    QSize,
    Qt,
    QThreadPool,
    QUrl,
    Signal,
)
from PySide6.QtGui import QImage, QImageReader, QPixmap
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkReply,
    QNetworkRequest,
)

from watched_anime.constants import APP_USER_AGENT
from watched_anime.database import PROJECT_ROOT


logger = logging.getLogger(__name__)


def resolve_image_source(image_url: str, image_url_local: str = "") -> str:
    """本地图片优先：本地相对路径对应的文件存在时返回本地绝对路径，否则回退远程 URL。"""
    local = image_url_local.strip()
    if local:
        local_path = PROJECT_ROOT / local
        if local_path.is_file():
            return str(local_path)
    return image_url.strip()


ImageCallback = Callable[[QPixmap | None], None]


@dataclass(slots=True)
class _PendingImage:
    width: int
    height: int
    callback: ImageCallback


@dataclass(slots=True)
class _DecodeBatch:
    path: Path
    width: int
    height: int
    remote_url: str
    callbacks: list[ImageCallback]
    signals: "_DecodeSignals | None" = None


class _DecodeSignals(QObject):
    finished = Signal(object, object)


class _DecodeTask(QRunnable):
    def __init__(
        self,
        key: tuple[str, int, int],
        path: Path,
        target: QSize,
        signals: _DecodeSignals,
    ) -> None:
        super().__init__()
        self._key = key
        self._path = path
        self._target = target
        self._signals = signals

    def run(self) -> None:
        try:
            image = self._read_scaled_image()
        except Exception:
            logger.exception("解码图片失败：path=%s", self._path)
            image = QImage()
        self._signals.finished.emit(self._key, image)

    def _read_scaled_image(self) -> QImage:
        reader = QImageReader(str(self._path))
        reader.setAutoTransform(True)
        source = reader.size()
        if (
            not source.isValid()
            or self._target.width() <= 0
            or self._target.height() <= 0
        ):
            return QImage()
        scaled = source.scaled(
            self._target,
            Qt.AspectRatioMode.KeepAspectRatio,
        )
        reader.setScaledSize(scaled)
        return reader.read()


class ImageLoader(QObject):
    def __init__(self, cache_dir: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.network = QNetworkAccessManager(self)
        self._max_concurrent = 2
        self._pending: dict[str, list[_PendingImage]] = {}
        self._replies: dict[QNetworkReply, tuple[str, Path]] = {}
        self._queue: deque[tuple[str, Path]] = deque()
        self._decode_batches: dict[tuple[str, int, int], _DecodeBatch] = {}
        self._decode_pool = QThreadPool(self)
        self._decode_pool.setMaxThreadCount(2)

    def load(
        self,
        url: str,
        target: QSize,
        callback: ImageCallback,
        *,
        cover: bool = True,
    ) -> None:
        del cover
        url = url.strip()
        if not url:
            callback(None)
            return

        local_path = Path(url)
        if local_path.is_absolute():
            if local_path.is_file():
                self._schedule_decode(
                    local_path,
                    target,
                    "",
                    callback,
                )
            else:
                callback(None)
            return

        cache_path = self._cache_path(url)
        if cache_path.exists():
            self._schedule_decode(
                cache_path,
                target,
                url,
                callback,
            )
            return
        self._queue_download(
            url,
            cache_path,
            target,
            callback,
        )

    def _queue_download(
        self,
        url: str,
        cache_path: Path,
        target: QSize,
        callback: ImageCallback,
    ) -> None:
        request = _PendingImage(
            width=target.width(),
            height=target.height(),
            callback=callback,
        )
        pending = self._pending.get(url)
        if pending is not None:
            pending.append(request)
            return
        self._pending[url] = [request]
        self._queue.append((url, cache_path))
        self._start_next_request()

    def _start_next_request(self) -> None:
        while (
            len(self._replies) < self._max_concurrent
            and self._queue
        ):
            url, cache_path = self._queue.popleft()
            if url not in self._pending:
                continue
            self._start_request(url, cache_path)

    def _start_request(self, url: str, cache_path: Path) -> None:
        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(15000)
        request.setRawHeader(
            b"User-Agent", APP_USER_AGENT.encode("ascii")
        )
        reply = self.network.get(request)
        self._replies[reply] = (url, cache_path)
        reply.finished.connect(lambda current=reply: self._finish(current))

    def _finish(self, reply: QNetworkReply) -> None:
        metadata = self._replies.pop(reply, None)
        if metadata is None:
            reply.deleteLater()
            return
        url, cache_path = metadata
        pending = self._pending.pop(url, [])
        network_error = reply.error()
        network_error_text = reply.errorString()
        cache_ready = False
        try:
            if network_error == QNetworkReply.NetworkError.NoError:
                payload = bytes(reply.readAll())
                if payload:
                    temporary = cache_path.with_suffix(".part")
                    temporary.write_bytes(payload)
                    os.replace(temporary, cache_path)
                    cache_ready = True
        except OSError:
            logger.exception("写入图片缓存失败：cache_path=%s", cache_path)
        finally:
            reply.deleteLater()

        if network_error != QNetworkReply.NetworkError.NoError:
            logger.warning(
                "图片下载失败：url=%s, error=%s",
                url,
                network_error_text,
            )

        if cache_ready:
            for request in pending:
                self._schedule_decode(
                    cache_path,
                    QSize(request.width, request.height),
                    url,
                    request.callback,
                )
        else:
            for request in pending:
                try:
                    request.callback(None)
                except RuntimeError:
                    pass
        self._start_next_request()

    def _schedule_decode(
        self,
        path: Path,
        target: QSize,
        remote_url: str,
        callback: ImageCallback,
    ) -> None:
        key = (str(path), target.width(), target.height())
        batch = self._decode_batches.get(key)
        if batch is not None:
            batch.callbacks.append(callback)
            return
        signals = _DecodeSignals(self)
        batch = _DecodeBatch(
            path=path,
            width=target.width(),
            height=target.height(),
            remote_url=remote_url,
            callbacks=[callback],
            signals=signals,
        )
        self._decode_batches[key] = batch
        signals.finished.connect(
            self._on_decode_finished,
            Qt.ConnectionType.QueuedConnection,
        )
        self._decode_pool.start(
            _DecodeTask(key, path, target, signals)
        )

    def _on_decode_finished(
        self,
        key: tuple[str, int, int],
        image: object,
    ) -> None:
        batch = self._decode_batches.pop(key, None)
        if batch is None:
            return
        if not isinstance(image, QImage) or image.isNull():
            if batch.remote_url:
                batch.path.unlink(missing_ok=True)
                for callback in batch.callbacks:
                    self._queue_download(
                        batch.remote_url,
                        batch.path,
                        QSize(batch.width, batch.height),
                        callback,
                    )
                return
            for callback in batch.callbacks:
                try:
                    callback(None)
                except RuntimeError:
                    pass
            return

        pixmap = QPixmap.fromImage(image)
        for callback in batch.callbacks:
            try:
                callback(pixmap)
            except RuntimeError:
                pass

    def _cache_path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.image"
