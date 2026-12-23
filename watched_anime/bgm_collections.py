from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Iterable

from watched_anime.bgm_episode_sync import BgmApiError
from watched_anime.constants import APP_USER_AGENT


logger = logging.getLogger(__name__)

BGM_API_BASE = "https://api.bgm.tv"


class BgmCollectionClient:
    PAGE_SIZE = 50
    ANIME_SUBJECT_TYPE = 2

    def __init__(
        self,
        *,
        base_url: str = BGM_API_BASE,
        user_agent: str = APP_USER_AGENT,
        request_timeout: int = 120,
        pagination_timeout: int = 120,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.user_agent = user_agent
        self.request_timeout = request_timeout
        self.pagination_timeout = pagination_timeout

    def fetch_all(
        self,
        username: str,
        collection_types: Iterable[int] | None = None,
    ) -> dict[int, list[dict[str, Any]]]:
        username = username.strip()
        if not username:
            raise BgmApiError("BGM 用户名或 UID 不能为空")

        if collection_types is None:
            selected_types = list(range(1, 6))
        else:
            selected_types = sorted(set(collection_types))
        if not selected_types:
            raise BgmApiError("请至少选择一种观看状态")
        if any(code not in range(1, 6) for code in selected_types):
            raise BgmApiError("观看状态参数不正确")

        collections: dict[int, list[dict[str, Any]]] = {}
        for collection_type in selected_types:
            collections[collection_type] = self._fetch_collection_type(
                username, collection_type
            )
        return collections

    def _fetch_collection_type(
        self, username: str, collection_type: int
    ) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        offset = 0
        previous_anchor: tuple[Any, Any, int] | None = None
        deadline = time.monotonic() + self.pagination_timeout
        path = f"/v0/users/{urllib.parse.quote(username, safe='')}/collections"

        while True:
            if time.monotonic() > deadline:
                logger.error(
                    "BGM 收藏分页超时：collection_type=%s, endpoint=GET %s, "
                    "pagination_timeout=%ss, offset=%d",
                    collection_type,
                    path,
                    self.pagination_timeout,
                    offset,
                )
                raise BgmApiError(
                    f"读取收藏类型 {collection_type} 超时，已停止分页："
                    f"GET {path}（超过 {self.pagination_timeout} 秒）"
                )
            payload = self._request(
                path,
                query={
                    "subject_type": self.ANIME_SUBJECT_TYPE,
                    "type": collection_type,
                    "limit": self.PAGE_SIZE,
                    "offset": offset,
                },
            )
            if not isinstance(payload, dict) or not isinstance(
                payload.get("data"), list
            ):
                raise BgmApiError("收藏接口返回格式不正确，缺少 data 数组")

            data = payload["data"]
            if not data:
                break

            # The API pages by offset. Track the first and last subject IDs as
            # anchors as well, so a repeated page cannot cause an endless loop.
            anchor = (
                self._subject_id(data[0]),
                self._subject_id(data[-1]),
                len(data),
            )
            if anchor == previous_anchor:
                raise BgmApiError(
                    f"收藏类型 {collection_type} 的分页锚点重复，已停止读取"
                )
            previous_anchor = anchor
            logger.debug(
                "读取 BGM 收藏：type=%d, offset=%d, limit=%d, anchor=%s",
                collection_type,
                offset,
                self.PAGE_SIZE,
                anchor,
            )
            records.extend(data)

            if len(data) < self.PAGE_SIZE:
                break
            next_offset = offset + len(data)
            if next_offset <= offset:
                raise BgmApiError("收藏接口分页锚点未前进，已停止读取")
            offset = next_offset

        logger.info(
            "BGM 收藏读取完成：type=%d, records=%d",
            collection_type,
            len(records),
        )
        return records

    @staticmethod
    def _subject_id(record: Any) -> Any:
        if not isinstance(record, dict):
            return None
        subject = record.get("subject")
        if isinstance(subject, dict):
            return subject.get("id") or record.get("subject_id")
        return record.get("subject_id")

    def _request(self, path: str, *, query: dict[str, Any]) -> Any:
        request_path = f"{path}?{urllib.parse.urlencode(query)}"
        url = f"{self.base_url}{request_path}"
        endpoint = f"GET {path}"
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/json",
                "User-Agent": self.user_agent,
            },
            method="GET",
        )
        started_at = time.monotonic()
        status: int | None = None
        logger.info(
            "BGM 请求开始：method=GET, path=%s, timeout=%ss",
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
                "BGM 请求成功：method=GET, path=%s, status=%s, elapsed_ms=%.1f",
                request_path,
                status,
                (time.monotonic() - started_at) * 1000,
            )
            return payload
        except urllib.error.HTTPError as error:
            elapsed_ms = (time.monotonic() - started_at) * 1000
            logger.error(
                "BGM 请求失败：method=GET, path=%s, status=%s, elapsed_ms=%.1f",
                request_path,
                error.code,
                elapsed_ms,
            )
            if error.code == 404:
                raise BgmApiError(
                    f"没有找到这个 BGM 用户：{endpoint}"
                ) from error
            raise BgmApiError(
                f"BGM 收藏接口返回 HTTP {error.code}：{endpoint}"
            ) from error
        except urllib.error.URLError as error:
            elapsed_ms = (time.monotonic() - started_at) * 1000
            if isinstance(error.reason, TimeoutError):
                logger.error(
                    "BGM 请求超时：method=GET, path=%s, timeout=%ss, "
                    "elapsed_ms=%.1f",
                    request_path,
                    self.request_timeout,
                    elapsed_ms,
                )
                raise BgmApiError(
                    f"BGM 收藏接口请求超时：{endpoint}"
                    f"（{self.request_timeout} 秒）"
                ) from error
            logger.error(
                "BGM 请求连接失败：method=GET, path=%s, elapsed_ms=%.1f, "
                "reason=%s",
                request_path,
                elapsed_ms,
                error.reason,
            )
            raise BgmApiError(
                f"BGM 收藏接口连接失败：{endpoint}；{error.reason}"
            ) from error
        except TimeoutError as error:
            elapsed_ms = (time.monotonic() - started_at) * 1000
            logger.error(
                "BGM 请求超时：method=GET, path=%s, timeout=%ss, "
                "elapsed_ms=%.1f",
                request_path,
                self.request_timeout,
                elapsed_ms,
            )
            raise BgmApiError(
                f"BGM 收藏接口请求超时：{endpoint}"
                f"（{self.request_timeout} 秒）"
            ) from error
        except (UnicodeError, json.JSONDecodeError) as error:
            elapsed_ms = (time.monotonic() - started_at) * 1000
            logger.error(
                "BGM 请求返回的 JSON 无法解析：method=GET, path=%s, "
                "status=%s, elapsed_ms=%.1f",
                request_path,
                status,
                elapsed_ms,
            )
            raise BgmApiError(
                f"BGM 收藏接口返回的 JSON 无法解析：{endpoint}"
            ) from error
