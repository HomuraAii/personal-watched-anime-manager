from __future__ import annotations

import argparse
import logging
import sys
import time

from PySide6.QtCore import QSettings
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from watched_anime.database import Database, default_data_dir
from watched_anime.logging_config import setup_logging
from watched_anime.repository import WatchedRepository
from watched_anime.ui.image_loader import ImageLoader
from watched_anime.ui.main_window import MainWindow
from watched_anime.ui.theme import APP_STYLE


def _parse_startup_args(argv: list[str]) -> tuple[str, list[str]]:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--bgm-token", default="")
    known, remaining = parser.parse_known_args(argv[1:])
    return known.bgm_token, [argv[0], *remaining]


def run(
    argv: list[str] | None = None, *, startup_started_at: float | None = None
) -> int:
    if startup_started_at is None:
        startup_started_at = time.perf_counter()

    arguments = list(sys.argv if argv is None else argv)
    bgm_token, qt_argv = _parse_startup_args(arguments)
    app = QApplication(qt_argv)
    app.setOrganizationName("PersonalTools")
    app.setApplicationName("WatchedAnimeManager")
    app.setStyle("Fusion")
    font = QFont()
    font.setFamilies(
        ["Segoe UI Variable Text", "Microsoft YaHei UI", "Yu Gothic UI", "Segoe UI"]
    )
    font.setPointSize(9)
    app.setFont(font)
    app.setStyleSheet(APP_STYLE)

    data_dir = default_data_dir()
    setup_logging(data_dir)
    logger = logging.getLogger(__name__)
    logger.info("应用启动：data_dir=%s", data_dir)
    database = Database(data_dir / "watched_anime.db")
    logger.info("数据库已初始化：%s", database.path)
    repository = WatchedRepository(database)
    image_loader = ImageLoader(data_dir / "image_cache")
    settings = QSettings("PersonalTools", "WatchedAnimeManager")
    window = MainWindow(
        repository,
        image_loader,
        settings,
        bgm_token=bgm_token,
    )
    app.aboutToQuit.connect(database.close)
    app.aboutToQuit.connect(lambda: logger.info("应用退出"))
    window.show()
    logger.info("程序启动总耗时：%.3f 秒", time.perf_counter() - startup_started_at)
    return app.exec()
