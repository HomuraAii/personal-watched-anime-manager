from __future__ import annotations

import logging
import os
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


logger = logging.getLogger(__name__)


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def default_data_dir() -> Path:
    override = os.environ.get("WATCHED_ANIME_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if getattr(sys, "frozen", False):
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "WatchedAnimeManager"
        return Path.home() / ".watched_anime_manager"
    return PROJECT_ROOT / "data"


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.execute("PRAGMA busy_timeout = 5000")
        self._initialize_schema()

    def _initialize_schema(self) -> None:
        schema_path = Path(__file__).with_name("schema.sql")
        schema_sql = schema_path.read_text(encoding="utf-8")
        self.connection.executescript(schema_sql)
        self._add_bgm_subject_id_if_missing()
        self._add_image_url_local_if_missing()
        self._add_base_subject_staff_if_missing()
        self._ensure_bgm_subject_id_unique_index()
        self.connection.commit()

    def _add_bgm_subject_id_if_missing(self) -> None:
        columns = {
            row["name"]
            for row in self.connection.execute("PRAGMA table_info(subject)")
        }
        if "bgm_subject_id" not in columns:
            self.connection.execute(
                "ALTER TABLE subject ADD COLUMN "
                "bgm_subject_id INTEGER DEFAULT NULL"
            )

    def _add_image_url_local_if_missing(self) -> None:
        columns = {
            row["name"]
            for row in self.connection.execute("PRAGMA table_info(subject)")
        }
        if "image_url_local" not in columns:
            self.connection.execute(
                "ALTER TABLE subject ADD COLUMN "
                "image_url_local TEXT NOT NULL DEFAULT ''"
            )

    def _add_base_subject_staff_if_missing(self) -> None:
        columns = {
            row["name"]
            for row in self.connection.execute("PRAGMA table_info(subject)")
        }
        if "base_subject_staff" not in columns:
            self.connection.execute(
                "ALTER TABLE subject ADD COLUMN "
                "base_subject_staff TEXT NOT NULL DEFAULT '[]'"
            )

    def _ensure_bgm_subject_id_unique_index(self) -> None:
        try:
            self.connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_subject_bgm_subject_id "
                "ON subject (bgm_subject_id)"
            )
        except sqlite3.IntegrityError as error:
            logger.warning(
                "数据库存在重复的 bgm_subject_id，未创建唯一索引：%s",
                error,
            )

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        try:
            self.connection.execute("BEGIN IMMEDIATE")
            yield self.connection
        except Exception:
            self.connection.rollback()
            raise
        else:
            self.connection.commit()

    def close(self) -> None:
        self.connection.close()
