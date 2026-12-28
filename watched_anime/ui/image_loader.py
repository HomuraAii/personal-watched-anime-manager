from __future__ import annotations

import hashlib
import logging
import os
from collections import OrderedDict
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QSize, Qt, QUrl
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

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


class ImageLoader(QObject):
    def __init__(self, cache_dir: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.network = QNetworkAccessManager(self)
        self._memory: OrderedDict[tuple[str, int, int, bool], QPixmap] = OrderedDict()
        self._memory_limit = 42
        self._pending: dict[tuple[str, int, int, bool], list[ImageCallback]] = {}
        self._replies: dict[QNetworkReply, tuple[str, int, int, bool, Path]] = {}

    def load(
        self,
        url: str,
        target: QSize,
        callback: ImageCallback,
        *,
        cover: bool = True,
    ) -> None:
        url = url.strip()
        if not url:
            callback(None)
            return

        key = (url, target.width(), target.height(), cover)
        cached = self._memory.get(key)
        if cached is not None:
            self._memory.move_to_end(key)
            callback(cached)
            return

        local_path = Path(url)
        if local_path.is_absolute():
            if local_path.is_file():
                pixmap = self._read_scaled(local_path, target, cover)
                if not pixmap.isNull():
                    self._remember(key, pixmap)
                    callback(pixmap)
                    return
            callback(None)
            return

        cache_path = self._cache_path(url)
        if cache_path.exists():
            pixmap = self._read_scaled(cache_path, target, cover)
            if not pixmap.isNull():
                self._remember(key, pixmap)
                callback(pixmap)
                return
            cache_path.unlink(missing_ok=True)

        callbacks = self._pending.setdefault(key, [])
        callbacks.append(callback)
        if len(callbacks) > 1:
            return

        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(15000)
        request.setRawHeader(
            b"User-Agent", APP_USER_AGENT.encode("ascii")
        )
        reply = self.network.get(request)
        self._replies[reply] = (
            url,
            target.width(),
            target.height(),
            cover,
            cache_path,
        )
        reply.finished.connect(lambda current=reply: self._finish(current))

    def _finish(self, reply: QNetworkReply) -> None:
        metadata = self._replies.pop(reply, None)
        if metadata is None:
            reply.deleteLater()
            return
        url, width, height, cover, cache_path = metadata
        key = (url, width, height, cover)
        callbacks = self._pending.pop(key, [])
        pixmap: QPixmap | None = None
        network_error = reply.error()
        network_error_text = reply.errorString()
        try:
            if network_error == QNetworkReply.NetworkError.NoError:
                payload = bytes(reply.readAll())
                if payload:
                    temporary = cache_path.with_suffix(".part")
                    temporary.write_bytes(payload)
                    os.replace(temporary, cache_path)
                    candidate = self._read_scaled(
                        cache_path, QSize(width, height), cover
                    )
                    if not candidate.isNull():
                        pixmap = candidate
                        self._remember(key, pixmap)
        except OSError:
            logger.exception("写入图片缓存失败：cache_path=%s", cache_path)
            pixmap = None
        finally:
            reply.deleteLater()

        if pixmap is None and network_error != QNetworkReply.NetworkError.NoError:
            logger.warning(
                "图片下载失败：url=%s, error=%s",
                url,
                network_error_text,
            )

        for callback in callbacks:
            try:
                callback(pixmap)
            except RuntimeError:
                pass

    def _cache_path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.image"

    def _read_scaled(self, path: Path, target: QSize, cover: bool) -> QPixmap:
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        source = reader.size()
        if not source.isValid() or target.width() <= 0 or target.height() <= 0:
            return QPixmap()

        if cover:
            scaled = source.scaled(
                target, Qt.AspectRatioMode.KeepAspectRatioByExpanding
            )
        else:
            scaled = source.scaled(
                target, Qt.AspectRatioMode.KeepAspectRatio
            )
        reader.setScaledSize(scaled)
        image = reader.read()
        if image.isNull():
            return QPixmap()
        pixmap = QPixmap.fromImage(image)
        if not cover:
            return pixmap
        x = max((pixmap.width() - target.width()) // 2, 0)
        y = max((pixmap.height() - target.height()) // 2, 0)
        return pixmap.copy(x, y, target.width(), target.height())

    def _remember(self, key: tuple[str, int, int, bool], pixmap: QPixmap) -> None:
        self._memory[key] = pixmap
        self._memory.move_to_end(key)
        while len(self._memory) > self._memory_limit:
            self._memory.popitem(last=False)
