from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Iterable

from watched_anime.bgm_episode_sync import BgmApiError
from watched_anime.constants import (
    APP_USER_AGENT,
    SUBJECT_TYPE_BY_LABEL,
    SUBJECT_TYPES,
)
from watched_anime.repository import (
    SeasonWorkInput,
    WatchedRepository,
)


logger = logging.getLogger(__name__)

BGM_API_BASE = "https://api.bgm.tv"
BGM_SEASON_PAGE_SIZE = 30
BGM_SEASON_TIMEOUT_SECONDS = 120
BGM_SEASON_SUBJECT_TYPE = SUBJECT_TYPE_BY_LABEL["动画"]


@dataclass(slots=True)
class SeasonImportResult:
    fetched: int = 0
    inserted: int = 0
    skipped: int = 0
    invalid: int = 0


class BgmSeasonClient:
    def __init__(
        self,
        *,
        base_url: str = BGM_API_BASE,
        user_agent: str = APP_USER_AGENT,
        request_timeout: int = BGM_SEASON_TIMEOUT_SECONDS,
        pagination_timeout: int = BGM_SEASON_TIMEOUT_SECONDS,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.user_agent = user_agent
        self.request_timeout = request_timeout
        self.pagination_timeout = pagination_timeout

    def fetch_month(self, year: int, month: int) -> list[dict[str, Any]]:
        selected_year = int(year)
        selected_month = int(month)
        if selected_year <= 0:
            raise ValueError("年份不正确")
        if selected_month not in range(1, 13):
            raise ValueError("月份需要为 1 到 12")

        records: list[dict[str, Any]] = []
        offset = 0
        previous_anchor: tuple[Any, Any, int] | None = None
        deadline = time.monotonic() + self.pagination_timeout
        while True:
            if time.monotonic() > deadline:
                logger.error(
                    "BGM 当季新番分页超时：year=%d, month=%d, offset=%d, "
                    "pagination_timeout=%ss",
                    selected_year,
                    selected_month,
                    offset,
                    self.pagination_timeout,
                )
                raise BgmApiError(
                    f"读取 BGM 当季新番超时：GET /v0/subjects"
                    f"（超过 {self.pagination_timeout} 秒）"
                )
            payload = self._request(
                {
                    "type": BGM_SEASON_SUBJECT_TYPE,
                    "sort": "date",
                    "year": selected_year,
                    "month": selected_month,
                    "limit": BGM_SEASON_PAGE_SIZE,
                    "offset": offset,
                }
            )
            if not isinstance(payload, dict) or not isinstance(
                payload.get("data"), list
            ):
                raise BgmApiError("当季新番接口返回格式不正确，缺少 data 数组")

            data = payload["data"]
            if not data:
                break
            anchor = (
                self._subject_id(data[0]),
                self._subject_id(data[-1]),
                len(data),
            )
            if anchor == previous_anchor:
                raise BgmApiError(
                    "BGM 当季新番分页锚点重复，已停止读取"
                )
            previous_anchor = anchor
            records.extend(item for item in data if isinstance(item, dict))
            if len(data) < BGM_SEASON_PAGE_SIZE:
                break

            total = self._non_negative_integer(payload.get("total"))
            if total is not None and offset + len(data) >= total:
                break
            next_offset = offset + len(data)
            if next_offset <= offset:
                raise BgmApiError(
                    "BGM 当季新番分页锚点未前进，已停止读取"
                )
            offset = next_offset

        logger.info(
            "BGM 当季新番读取完成：year=%d, month=%d, records=%d",
            selected_year,
            selected_month,
            len(records),
        )
        return records

    def _request(self, query: dict[str, Any]) -> Any:
        path = "/v0/subjects"
        request_path = f"{path}?{urllib.parse.urlencode(query)}"
        request = urllib.request.Request(
            f"{self.base_url}{request_path}",
            headers={
                "Accept": "application/json",
                "User-Agent": self.user_agent,
            },
            method="GET",
        )
        started_at = time.monotonic()
        status: int | None = None
        logger.info(
            "BGM 当季新番请求开始：method=GET, path=%s, timeout=%ss",
            request_path,
            self.request_timeout,
        )
        try:
            with urllib.request.urlopen(
                request, timeout=self.request_timeout
            ) as response:
                status = response.status
                payload = json.loads(response.read().decode("utf-8"))
            logger.info(
                "BGM 当季新番请求成功：method=GET, path=%s, status=%s, "
                "elapsed_ms=%.1f",
                request_path,
                status,
                (time.monotonic() - started_at) * 1000,
            )
            return payload
        except urllib.error.HTTPError as error:
            detail = self._response_detail(error)
            suffix = f"；响应：{detail}" if detail else ""
            logger.error(
                "BGM 当季新番请求失败：method=GET, path=%s, status=%s, "
                "elapsed_ms=%.1f",
                request_path,
                error.code,
                (time.monotonic() - started_at) * 1000,
            )
            raise BgmApiError(
                f"BGM 当季新番接口返回 HTTP {error.code}："
                f"GET {path}{suffix}"
            ) from error
        except urllib.error.URLError as error:
            elapsed_ms = (time.monotonic() - started_at) * 1000
            if isinstance(error.reason, TimeoutError):
                logger.error(
                    "BGM 当季新番请求超时：method=GET, path=%s, timeout=%ss, "
                    "elapsed_ms=%.1f",
                    request_path,
                    self.request_timeout,
                    elapsed_ms,
                )
                raise BgmApiError(
                    f"BGM 当季新番接口请求超时：GET {path}"
                    f"（{self.request_timeout} 秒）"
                ) from error
            logger.error(
                "BGM 当季新番请求连接失败：method=GET, path=%s, elapsed_ms=%.1f, "
                "reason=%s",
                request_path,
                elapsed_ms,
                error.reason,
            )
            raise BgmApiError(
                f"BGM 当季新番接口连接失败：GET {path}；{error.reason}"
            ) from error
        except TimeoutError as error:
            logger.error(
                "BGM 当季新番请求超时：method=GET, path=%s, timeout=%ss",
                request_path,
                self.request_timeout,
            )
            raise BgmApiError(
                f"BGM 当季新番接口请求超时：GET {path}"
                f"（{self.request_timeout} 秒）"
            ) from error
        except (UnicodeError, json.JSONDecodeError) as error:
            logger.error(
                "BGM 当季新番响应 JSON 无法解析：method=GET, path=%s, "
                "status=%s",
                request_path,
                status,
            )
            raise BgmApiError(
                f"BGM 当季新番接口返回的 JSON 无法解析：GET {path}"
            ) from error

    @staticmethod
    def _response_detail(error: urllib.error.HTTPError) -> str:
        try:
            body = error.read().decode("utf-8", errors="replace")
            payload = json.loads(body) if body else {}
        except (OSError, ValueError):
            return ""
        if isinstance(payload, dict):
            return str(
                payload.get("description")
                or payload.get("title")
                or ""
            ).strip()
        return ""

    @staticmethod
    def _subject_id(record: Any) -> Any:
        return record.get("id") if isinstance(record, dict) else None

    @staticmethod
    def _non_negative_integer(value: Any) -> int | None:
        try:
            number = int(value)
        except (TypeError, ValueError):
            return None
        return number if number >= 0 else None


class BgmSeasonImporter:
    def __init__(self, repository: WatchedRepository) -> None:
        self.repository = repository

    def import_subjects(
        self,
        records: Iterable[dict[str, Any]],
    ) -> SeasonImportResult:
        selected_records = list(records)
        result = SeasonImportResult(fetched=len(selected_records))
        works: list[SeasonWorkInput] = []
        # The API returns newest dates first. Repository lists by newest ID
        # first, so reverse the source order to keep the same display order.
        for record in reversed(selected_records):
            try:
                works.append(self._convert(record))
            except (TypeError, ValueError, KeyError):
                result.invalid += 1

        if works:
            result.inserted, result.skipped = self.repository.import_season_many(
                works
            )
        logger.info(
            "BGM 当季新番写入完成：fetched=%d, inserted=%d, skipped=%d, "
            "invalid=%d",
            result.fetched,
            result.inserted,
            result.skipped,
            result.invalid,
        )
        return result

    def _convert(self, raw: Any) -> SeasonWorkInput:
        if not isinstance(raw, dict):
            raise ValueError("记录不是对象")

        name = self._text(raw.get("name"))
        if not name:
            raise ValueError("缺少作品名称")

        bgm_subject_id = self._positive_id(raw.get("id"))
        if bgm_subject_id is None:
            raise ValueError("缺少 BGM 条目 ID")

        subject_type_code = self._integer(raw.get("type"))
        if (
            subject_type_code not in SUBJECT_TYPES
            or subject_type_code != BGM_SEASON_SUBJECT_TYPE
        ):
            raise ValueError("条目类型不是动画")

        images = raw.get("images")
        image_url = ""
        if isinstance(images, dict):
            for key in ("large", "medium", "common", "small", "grid"):
                image_url = self._text(images.get(key))
                if image_url:
                    break

        tags: list[str] = []
        seen_tags: set[str] = set()
        raw_tags = raw.get("tags")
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

        infobox = raw.get("infobox")
        if not isinstance(infobox, list):
            infobox = []

        return SeasonWorkInput(
            bgm_subject_id=bgm_subject_id,
            name=name,
            name_cn=self._text(raw.get("name_cn")),
            summary=self._text(raw.get("summary")),
            image_url=image_url,
            air_date=self._text(raw.get("date")),
            total_episodes=self._episode_total(raw),
            total_volumes=self._positive_or_unknown(raw.get("volumes")),
            score=self._score(raw),
            subject_type_code=subject_type_code,
            tags=tags,
            base_subject_staff=json.dumps(
                infobox,
                ensure_ascii=False,
                separators=(",", ":"),
            ),
        )

    @classmethod
    def _episode_total(cls, raw: dict[str, Any]) -> int:
        total_episodes = cls._positive_or_unknown(raw.get("total_episodes"))
        if total_episodes > 0:
            return total_episodes
        return cls._positive_or_unknown(raw.get("eps"))

    @classmethod
    def _score(cls, raw: dict[str, Any]) -> float:
        rating = raw.get("rating")
        score = rating.get("score") if isinstance(rating, dict) else None
        return cls._rating(score)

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

    @staticmethod
    def _rating(value: Any) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return -1.0
        return round(number, 2) if number > 0 else -1.0
