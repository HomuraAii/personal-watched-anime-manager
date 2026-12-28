from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from watched_anime.constants import APP_USER_AGENT, WATCHED_STATUSES
from watched_anime.models import BgmSyncCandidate


logger = logging.getLogger(__name__)

BGM_API_BASE = "https://api.bgm.tv"
BGM_USER_AGENT = APP_USER_AGENT


class BgmApiError(RuntimeError):
    pass


class BgmAuthError(BgmApiError):
    pass


@dataclass(slots=True)
class EpisodeSyncResult:
    total: int = 0
    synced_subjects: int = 0
    already_synced: int = 0
    skipped_no_progress: int = 0
    failed: int = 0
    episodes_marked: int = 0
    errors: list[str] = field(default_factory=list)


class BgmEpisodeClient:
    def __init__(
        self,
        token: str,
        *,
        base_url: str = BGM_API_BASE,
        user_agent: str = BGM_USER_AGENT,
        timeout: int = 120,
    ) -> None:
        self.token = token.strip()
        if not self.token:
            raise BgmAuthError("未提供 BGM Token")
        self.base_url = base_url.rstrip("/")
        self.user_agent = user_agent
        self.timeout = timeout

    def sync_all(
        self, candidates: list[BgmSyncCandidate]
    ) -> EpisodeSyncResult:
        result = EpisodeSyncResult(total=len(candidates))
        logger.info("开始批量同步 BGM 收看记录：subjects=%d", len(candidates))
        for candidate in candidates:
            if candidate.bgm_subject_id is None:
                message = f"{candidate.display_title}：缺少 BGM 条目 ID，无法同步"
                logger.error(
                    "BGM 同步失败，缺少 bgm_subject_id：subject_id=%s, title=%s",
                    candidate.subject_id,
                    candidate.display_title,
                )
                raise BgmApiError(message)
            if candidate.ep_status <= 0:
                result.skipped_no_progress += 1
                logger.info(
                    "跳过 BGM 同步，本地没有观看进度："
                    "subject_id=%s, bgm_subject_id=%s, title=%s, ep_status=%s",
                    candidate.subject_id,
                    candidate.bgm_subject_id,
                    candidate.display_title,
                    candidate.ep_status,
                )
                continue
            logger.info(
                "开始同步单个作品：subject_id=%s, bgm_subject_id=%s, "
                "title=%s, ep_status=%s",
                candidate.subject_id,
                candidate.bgm_subject_id,
                candidate.display_title,
                candidate.ep_status,
            )
            try:
                episode_ids = self._episode_ids_to_mark_watched(
                    candidate.bgm_subject_id,
                    candidate.ep_status,
                )
                if not episode_ids:
                    result.already_synced += 1
                    logger.info(
                        "无需更新 BGM：subject_id=%s, bgm_subject_id=%s, "
                        "title=%s, ep_status=%s，远端未找到需要标注的未收藏章节",
                        candidate.subject_id,
                        candidate.bgm_subject_id,
                        candidate.display_title,
                        candidate.ep_status,
                    )
                    continue
                logger.info(
                    "准备更新 BGM 章节：subject_id=%s, bgm_subject_id=%s, "
                    "title=%s, count=%d, episode_ids=%s",
                    candidate.subject_id,
                    candidate.bgm_subject_id,
                    candidate.display_title,
                    len(episode_ids),
                    episode_ids,
                )
                self._mark_watched(
                    candidate.bgm_subject_id,
                    episode_ids,
                )
                result.synced_subjects += 1
                result.episodes_marked += len(episode_ids)
                logger.info(
                    "BGM 集数同步成功：subject_id=%s, bgm_subject_id=%s, "
                    "episodes=%d, episode_ids=%s",
                    candidate.subject_id,
                    candidate.bgm_subject_id,
                    len(episode_ids),
                    episode_ids,
                )
            except BgmAuthError:
                logger.error(
                    "BGM 认证失败，终止同步：bgm_subject_id=%s",
                    candidate.bgm_subject_id,
                )
                raise
            except (BgmApiError, OSError, ValueError) as error:
                result.failed += 1
                message = (
                    f"{candidate.display_title}（{candidate.bgm_subject_id}）：{error}"
                )
                result.errors.append(message)
                logger.warning("BGM 集数同步失败：%s", message)
        logger.info(
            "BGM 收看记录同步汇总：total=%d, synced=%d, already_synced=%d, "
            "no_progress=%d, failed=%d, episodes_marked=%d",
            result.total,
            result.synced_subjects,
            result.already_synced,
            result.skipped_no_progress,
            result.failed,
            result.episodes_marked,
        )
        return result

    def complete_subject(
        self,
        subject_id: int,
        local_ep_status: int,
        *,
        rate: int | None = None,
        comment: str = "",
    ) -> int:
        if subject_id is None or subject_id <= 0:
            raise BgmApiError("缺少 BGM 条目 ID，无法标记为看过")
        if rate is not None and not 1 <= rate <= 10:
            raise BgmApiError("BGM 评分需要为 1 到 10 的整数")

        episode_ids = self._episode_ids_to_mark_watched(
            subject_id, local_ep_status
        )
        self._mark_watched(subject_id, episode_ids)
        json_body: dict[str, Any] = {
            "type": 2,
            "comment": comment.strip(),
        }
        if rate is not None:
            json_body["rate"] = rate
        self._request(
            "PATCH",
            f"/v0/users/-/collections/{subject_id}",
            json_body=json_body,
        )
        logger.info(
            "BGM 条目已标记为看过：bgm_subject_id=%s, episodes=%d, rated=%s",
            subject_id,
            len(episode_ids),
            rate is not None,
        )
        return len(episode_ids)

    def set_collection_status(
        self,
        subject_id: int,
        status_code: int,
        *,
        rate: int | None = None,
        comment: str = "",
        ep_status: int | None = None,
        vol_status: int | None = None,
        private: bool | None = None,
    ) -> None:
        """按本地观看状态码修改 BGM 收藏状态（type 与本地状态码一致）。"""
        if subject_id is None or subject_id <= 0:
            raise BgmApiError("缺少 BGM 条目 ID，无法修改收藏状态")
        if status_code not in WATCHED_STATUSES:
            raise BgmApiError(f"未知的观看状态码：{status_code}")
        if rate is not None and not 1 <= rate <= 10:
            raise BgmApiError("BGM 评分需要为 1 到 10 的整数")
        json_body: dict[str, Any] = {
            "type": status_code,
            "comment": comment.strip(),
        }
        if rate is not None:
            json_body["rate"] = rate
        if ep_status is not None and ep_status > 0:
            json_body["ep_status"] = ep_status
        if vol_status is not None and vol_status > 0:
            json_body["vol_status"] = vol_status
        if private is not None:
            json_body["private"] = private
        self._request(
            "POST",
            f"/v0/users/-/collections/{subject_id}",
            json_body=json_body,
        )
        logger.info(
            "BGM 收藏状态已更新：bgm_subject_id=%s, type=%s, rated=%s",
            subject_id,
            status_code,
            rate is not None,
        )

    def _episode_ids_to_mark_watched(
        self,
        subject_id: int,
        local_ep_status: int,
    ) -> list[int]:
        offset = 0
        limit = 10
        episode_ids: list[int] = []
        while True:
            payload = self._request(
                "GET",
                f"/v0/users/-/collections/{subject_id}/episodes",
                query={
                    "offset": offset,
                    "limit": limit,
                    "episode_type": 0,
                },
            )
            logger.debug(
                "读取 BGM 章节收藏：bgm_subject_id=%s, offset=%d, limit=%d, "
                "episode_type=0",
                subject_id,
                offset,
                limit,
            )
            if not isinstance(payload, dict):
                raise BgmApiError("章节接口返回格式不正确")
            data = payload.get("data") or []
            if not isinstance(data, list):
                raise BgmApiError("章节接口缺少 data 数组")
            for item in data:
                if not isinstance(item, dict):
                    continue
                if int(item.get("type", -1)) != 0:
                    continue
                episode = item.get("episode")
                if not isinstance(episode, dict):
                    continue
                episode_number = int(episode.get("ep") or episode.get("sort") or 0)
                episode_id = int(episode.get("id") or 0)
                if (
                    episode_id > 0
                    and 0 < episode_number <= local_ep_status
                ):
                    episode_ids.append(episode_id)
            if len(data) < limit:
                break
            offset += len(data)
        return episode_ids

    def _mark_watched(
        self,
        subject_id: int,
        episode_ids: list[int],
    ) -> None:
        if subject_id <= 0:
            raise BgmApiError("缺少 BGM 条目 ID，无法更新章节收藏")

        for start in range(0, len(episode_ids), 25):
            batch = episode_ids[start : start + 25]
            self._request(
                "PATCH",
                f"/v0/users/-/collections/{subject_id}/episodes",
                json_body={
                    "episode_id": batch,
                    "type": 2,
                },
            )
            logger.debug(
                "发送 BGM 章节更新：bgm_subject_id=%s, batch_size=%d, type=2",
                subject_id,
                len(batch),
            )

    def _request(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        request_path = path
        if query:
            request_path = f"{path}?{urllib.parse.urlencode(query)}"
        url = f"{self.base_url}{request_path}"
        endpoint = f"{method} {path}"
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.token}",
            "User-Agent": self.user_agent,
        }
        data = None
        if json_body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(json_body).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=data,
            headers=headers,
            method=method,
        )
        started_at = time.monotonic()
        status: int | None = None
        logger.info(
            "BGM 请求开始：method=%s, path=%s, timeout=%ss",
            method,
            request_path,
            self.timeout,
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                status = response.status
                if status == 204:
                    payload = None
                else:
                    raw = response.read()
                    payload = (
                        json.loads(raw.decode("utf-8")) if raw else None
                    )
            logger.info(
                "BGM 请求成功：method=%s, path=%s, status=%s, elapsed_ms=%.1f",
                method,
                request_path,
                status,
                (time.monotonic() - started_at) * 1000,
            )
            return payload
        except urllib.error.HTTPError as error:
            elapsed_ms = (time.monotonic() - started_at) * 1000
            if error.code in (401, 403):
                logger.error(
                    "BGM 请求认证失败：method=%s, path=%s, status=%s, "
                    "elapsed_ms=%.1f",
                    method,
                    request_path,
                    error.code,
                    elapsed_ms,
                )
                raise BgmAuthError(
                    f"BGM 认证失败，请检查 Token 是否有效：{endpoint}"
                ) from error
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
            suffix = f"：{detail}" if detail else ""
            logger.error(
                "BGM 请求失败：method=%s, path=%s, status=%s, elapsed_ms=%.1f",
                method,
                request_path,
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
                    "BGM 请求超时：method=%s, path=%s, timeout=%ss, "
                    "elapsed_ms=%.1f",
                    method,
                    request_path,
                    self.timeout,
                    elapsed_ms,
                )
                raise BgmApiError(
                    f"BGM 接口请求超时：{endpoint}（{self.timeout} 秒）"
                ) from error
            logger.error(
                "BGM 请求连接失败：method=%s, path=%s, elapsed_ms=%.1f, "
                "reason=%s",
                method,
                request_path,
                elapsed_ms,
                error.reason,
            )
            raise BgmApiError(
                f"BGM 接口连接失败：{endpoint}；{error.reason}"
            ) from error
        except TimeoutError as error:
            elapsed_ms = (time.monotonic() - started_at) * 1000
            logger.error(
                "BGM 请求超时：method=%s, path=%s, timeout=%ss, "
                "elapsed_ms=%.1f",
                method,
                request_path,
                self.timeout,
                elapsed_ms,
            )
            raise BgmApiError(
                f"BGM 接口请求超时：{endpoint}（{self.timeout} 秒）"
            ) from error
        except (UnicodeError, json.JSONDecodeError) as error:
            elapsed_ms = (time.monotonic() - started_at) * 1000
            logger.error(
                "BGM 请求返回的 JSON 无法解析：method=%s, path=%s, "
                "status=%s, elapsed_ms=%.1f",
                method,
                request_path,
                status,
                elapsed_ms,
            )
            raise BgmApiError(
                f"BGM 接口返回的 JSON 无法解析：{endpoint}"
            ) from error
