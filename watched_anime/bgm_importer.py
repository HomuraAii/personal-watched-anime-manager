from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from watched_anime.constants import (
    SUBJECT_TYPES,
    WATCHED_STATUSES,
)
from watched_anime.repository import WatchedRepository, WorkInput


logger = logging.getLogger(__name__)

BGM_FILE_STATUS: dict[str, int] = {
    "想看.json": 1,
    "看过.json": 2,
    "在看.json": 3,
    "搁置.json": 4,
    "抛弃.json": 5,
}


@dataclass(slots=True)
class ImportResult:
    files_read: int = 0
    inserted: int = 0
    skipped: int = 0
    invalid: int = 0
    errors: list[str] = field(default_factory=list)


class BgmFolderImporter:
    def __init__(self, repository: WatchedRepository) -> None:
        self.repository = repository

    def import_directory(self, directory: Path | str) -> ImportResult:
        root = Path(directory)
        if not root.is_dir():
            raise FileNotFoundError(f"目录不存在：{root}")
        files = [
            root / filename
            for filename in BGM_FILE_STATUS
            if (root / filename).is_file()
        ]
        return self.import_files(files)

    def import_files(self, files: Iterable[Path | str]) -> ImportResult:
        result = ImportResult()
        works: list[WorkInput] = []
        selected_files = list(files)
        logger.info("开始导入 JSON：files=%d", len(selected_files))
        for raw_path in selected_files:
            path = Path(raw_path)
            filename = path.name
            if not path.is_file():
                result.errors.append(f"{filename}：文件不存在")
                continue
            if path.suffix.lower() != ".json":
                result.errors.append(f"{filename}：不是 JSON 文件")
                continue
            status_code = BGM_FILE_STATUS.get(filename, -1)
            try:
                payload = json.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeError, json.JSONDecodeError) as error:
                result.errors.append(f"{filename}：{error}")
                logger.warning("读取 JSON 失败：file=%s, error=%s", path, error)
                continue

            records = payload.get("data") if isinstance(payload, dict) else payload
            if not isinstance(records, list):
                result.errors.append(f"{filename}：缺少 data 数组")
                logger.warning("JSON 缺少 data 数组：file=%s", path)
                continue
            result.files_read += 1
            works.extend(self._convert_records(records, status_code, result))

        result.inserted, result.skipped = self.repository.import_many(works)
        logger.info(
            "JSON 导入完成：files=%d, inserted=%d, rejected=%d, invalid=%d",
            result.files_read,
            result.inserted,
            result.skipped,
            result.invalid,
        )
        for error in result.errors:
            logger.warning("导入错误：%s", error)
        return result

    def import_collections(
        self, collections: dict[int, list[dict[str, Any]]]
    ) -> ImportResult:
        result = ImportResult()
        works: list[WorkInput] = []
        for status_code in range(1, 6):
            records = collections.get(status_code, [])
            works.extend(self._convert_records(records, status_code, result))

        result.inserted, result.skipped = self.repository.import_many(works)
        logger.info(
            "BGM 在线收藏导入完成：inserted=%d, rejected=%d, invalid=%d",
            result.inserted,
            result.skipped,
            result.invalid,
        )
        return result

    def _convert_records(
        self, records: list[dict[str, Any]], status_code: int, result: ImportResult
    ) -> list[WorkInput]:
        works: list[WorkInput] = []
        # Source arrays are newest-first. Reverse them so generated IDs retain
        # the same order after the repository sorts them newest-first again.
        for record in reversed(records):
            try:
                works.append(self._convert(record, status_code))
            except (TypeError, ValueError, KeyError):
                result.invalid += 1
        return works

    def _convert(self, raw: Any, status_code: int) -> WorkInput:
        if not isinstance(raw, dict):
            raise ValueError("记录不是对象")
        subject = raw.get("subject")
        if not isinstance(subject, dict):
            raise ValueError("缺少 subject")

        name = self._text(subject.get("name"))
        if not name:
            raise ValueError("缺少作品名称")

        subject_type_code = self._integer(subject.get("type"))
        if subject_type_code not in SUBJECT_TYPES:
            subject_type_code = -1

        images = subject.get("images")
        image_url = ""
        if isinstance(images, dict):
            for key in ("large", "medium", "common", "small", "grid"):
                image_url = self._text(images.get(key))
                if image_url:
                    break

        raw_tags = subject.get("tags")
        tags: list[str] = []
        seen_tags: set[str] = set()
        if isinstance(raw_tags, list):
            for raw_tag in raw_tags:
                tag_name = (
                    self._text(raw_tag.get("name"))
                    if isinstance(raw_tag, dict)
                    else self._text(raw_tag)
                )
                if tag_name and tag_name not in seen_tags:
                    seen_tags.add(tag_name)
                    tags.append(tag_name)

        imported_status = self._integer(raw.get("type"))
        if status_code not in WATCHED_STATUSES:
            if imported_status in WATCHED_STATUSES:
                status_code = imported_status
            else:
                raise ValueError("无法识别观看状态")

        return WorkInput(
            bgm_subject_id=self._positive_id(subject.get("id")),
            name=name,
            name_cn=self._text(subject.get("name_cn")),
            summary=self._text(subject.get("short_summary")),
            image_url=image_url,
            air_date=self._text(subject.get("date")),
            total_episodes=self._positive_or_unknown(subject.get("eps")),
            total_volumes=self._positive_or_unknown(subject.get("volumes")),
            score=self._rating(subject.get("score")),
            subject_type_code=subject_type_code,
            watched_status_code=status_code,
            ep_status=self._progress(raw.get("ep_status")),
            vol_status=self._progress(raw.get("vol_status")),
            rate=self._rating(raw.get("rate")),
            comment=self._text(raw.get("comment")),
            is_private=self._boolean(raw.get("private")),
            tags=tags,
            staff=[],
            cast=[],
        )

    @classmethod
    def _positive_id(cls, value: Any) -> int | None:
        number = cls._integer(value)
        return number if number > 0 else None

    @staticmethod
    def _text(value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @staticmethod
    def _integer(value: Any) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return -1

    @classmethod
    def _positive_or_unknown(cls, value: Any) -> int:
        number = cls._integer(value)
        return number if number > 0 else -1

    @classmethod
    def _progress(cls, value: Any) -> int:
        number = cls._integer(value)
        return number if number >= 0 else -1

    @staticmethod
    def _rating(value: Any) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return -1.0
        return round(number, 2) if number > 0 else -1.0

    @staticmethod
    def _boolean(value: Any) -> int:
        if isinstance(value, bool):
            return int(value)
        if value in (0, 1):
            return int(value)
        return -1
