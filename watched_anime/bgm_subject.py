from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from watched_anime.bgm_episode_sync import BgmApiError
from watched_anime.constants import APP_USER_AGENT


logger = logging.getLogger(__name__)

BGM_API_BASE = "https://api.bgm.tv"
BGM_USER_AGENT = APP_USER_AGENT
BGM_SUBJECT_TIMEOUT_SECONDS = 120
BGM_SUBJECT_TIMEOUT_MS = BGM_SUBJECT_TIMEOUT_SECONDS * 1000


@dataclass(slots=True)
class BgmSubjectData:
    bgm_subject_id: int
    name: str
    name_cn: str
    air_date: str
    summary: str
    total_episodes: int
    image_url: str
    tags: list[str]
    base_subject_staff: str


class BgmSubjectClient:
    def __init__(
        self,
        *,
        base_url: str = BGM_API_BASE,
        user_agent: str = BGM_USER_AGENT,
        timeout: int = BGM_SUBJECT_TIMEOUT_SECONDS,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.user_agent = user_agent
        self.timeout = timeout

    def fetch(self, subject_id: int) -> BgmSubjectData:
        if subject_id <= 0:
            raise BgmApiError("BGM 条目 ID 需要为正整数")

        path = f"/v0/subjects/{subject_id}"
        endpoint = f"GET {path}"
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            headers={
                "Accept": "application/json",
                "User-Agent": self.user_agent,
            },
            method="GET",
        )
        started_at = time.monotonic()
        logger.info(
            "BGM 条目请求开始：method=GET, path=%s, timeout=%ss",
            path,
            self.timeout,
        )
        try:
            with urllib.request.urlopen(
                request, timeout=self.timeout
            ) as response:
                status = response.status
                raw = response.read()
            try:
                payload = json.loads(raw.decode("utf-8"))
                result = parse_bgm_subject_payload(subject_id, payload)
            except (UnicodeError, json.JSONDecodeError) as error:
                logger.error(
                    "BGM 条目响应 JSON 无法解析：method=GET, path=%s, "
                    "status=%s",
                    path,
                    status,
                )
                raise BgmApiError(
                    f"BGM 条目接口返回的 JSON 无法解析：{endpoint}"
                ) from error
            except ValueError as error:
                logger.error(
                    "BGM 条目响应格式不正确：method=GET, path=%s, "
                    "status=%s, error=%s",
                    path,
                    status,
                    error,
                )
                raise BgmApiError(f"{error}：{endpoint}") from error
            logger.info(
                "BGM 条目请求成功：method=GET, path=%s, status=%s, "
                "elapsed_ms=%.1f",
                path,
                status,
                (time.monotonic() - started_at) * 1000,
            )
            return result
        except urllib.error.HTTPError as error:
            elapsed_ms = (time.monotonic() - started_at) * 1000
            detail = ""
            try:
                body = error.read().decode("utf-8", errors="replace")
                payload = json.loads(body) if body else {}
                detail = str(
                    payload.get("description")
                    or payload.get("title")
                    or body[:200]
                )
            except (ValueError, OSError):
                detail = ""
            suffix = f"；响应：{detail}" if detail else ""
            logger.error(
                "BGM 条目请求失败：method=GET, path=%s, status=%s, "
                "elapsed_ms=%.1f",
                path,
                error.code,
                elapsed_ms,
            )
            raise BgmApiError(
                f"BGM 接口返回 HTTP {error.code}：{endpoint}{suffix}"
            ) from error
        except urllib.error.URLError as error:
            elapsed_ms = (time.monotonic() - started_at) * 1000
            if isinstance(error.reason, TimeoutError):
                logger.error(
                    "BGM 条目请求超时：method=GET, path=%s, timeout=%ss, "
                    "elapsed_ms=%.1f",
                    path,
                    self.timeout,
                    elapsed_ms,
                )
                raise BgmApiError(
                    f"BGM 接口请求超时：{endpoint}（{self.timeout} 秒）"
                ) from error
            logger.error(
                "BGM 条目请求连接失败：method=GET, path=%s, elapsed_ms=%.1f, "
                "reason=%s",
                path,
                elapsed_ms,
                error.reason,
            )
            raise BgmApiError(
                f"BGM 接口连接失败：{endpoint}；{error.reason}"
            ) from error
        except TimeoutError as error:
            elapsed_ms = (time.monotonic() - started_at) * 1000
            logger.error(
                "BGM 条目请求超时：method=GET, path=%s, timeout=%ss, "
                "elapsed_ms=%.1f",
                path,
                self.timeout,
                elapsed_ms,
            )
            raise BgmApiError(
                f"BGM 接口请求超时：{endpoint}（{self.timeout} 秒）"
            ) from error


def parse_bgm_subject_payload(
    subject_id: int, payload: object
) -> BgmSubjectData:
    if not isinstance(payload, dict):
        raise ValueError("BGM 条目响应格式不正确")

    name = _text(payload.get("name"))
    if not name:
        raise ValueError("BGM 条目缺少作品名称")

    images = payload.get("images")
    image_url = ""
    if isinstance(images, dict):
        for key in ("large", "medium", "common", "small", "grid"):
            image_url = _text(images.get(key))
            if image_url:
                break

    tags: list[str] = []
    seen_tags: set[str] = set()
    raw_tags = payload.get("tags")
    if isinstance(raw_tags, list):
        for raw_tag in raw_tags:
            tag_name = (
                _text(raw_tag.get("name"))
                if isinstance(raw_tag, dict)
                else _text(raw_tag)
            )
            if tag_name and tag_name not in seen_tags:
                seen_tags.add(tag_name)
                tags.append(tag_name)

    infobox = payload.get("infobox")
    if not isinstance(infobox, list):
        infobox = []

    return BgmSubjectData(
        bgm_subject_id=_positive_integer(payload.get("id")) or subject_id,
        name=name,
        name_cn=_text(payload.get("name_cn")),
        air_date=_text(payload.get("date")),
        summary=_text(payload.get("summary")),
        total_episodes=_positive_or_unknown(payload.get("total_episodes")),
        image_url=image_url,
        tags=tags,
        base_subject_staff=json.dumps(
            infobox,
            ensure_ascii=False,
            separators=(",", ":"),
        ),
    )


def parse_staff_infobox(raw_json: str) -> list[tuple[str, str]]:
    text = raw_json.strip()
    if not text:
        return []
    try:
        payload = json.loads(text)
    except (TypeError, json.JSONDecodeError):
        return []
    if not isinstance(payload, list):
        return []

    entries: list[tuple[str, str]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        key = _text(item.get("key"))
        value = _format_infobox_value(item.get("value"))
        if key or value:
            entries.append((key, value))
    return entries


def staff_infobox_text(raw_json: str) -> str:
    return "\n".join(
        f"{key}：{value}" if key else f"：{value}"
        for key, value in parse_staff_infobox(raw_json)
    )


def staff_infobox_json_from_text(text: str) -> str:
    entries: list[dict[str, str]] = []
    for line_number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        separators = [
            position
            for separator in ("：", ":")
            if (position := line.find(separator)) >= 0
        ]
        if not separators:
            raise ValueError(
                f"Staff 第 {line_number} 行需要写成：key：value"
            )
        separator_index = min(separators)
        key = line[:separator_index]
        value = line[separator_index + 1 :]
        key = key.strip()
        value = value.strip()
        if not key and not value:
            continue
        entries.append({"key": key, "value": value})
    return json.dumps(entries, ensure_ascii=False, separators=(",", ":"))


def _format_infobox_value(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if value is None:
        return ""
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if isinstance(item, dict):
                raw_part = item.get("v")
                if raw_part is None:
                    raw_part = item.get("value")
            else:
                raw_part = item
            part = _text(raw_part)
            if part:
                parts.append(part)
        return "、".join(parts)
    if isinstance(value, dict):
        return json.dumps(
            value,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    return str(value).strip()


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _positive_integer(value: object) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _positive_or_unknown(value: object) -> int:
    number = _positive_integer(value)
    return number if number is not None else -1
