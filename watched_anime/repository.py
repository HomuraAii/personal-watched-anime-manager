from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Iterable

from watched_anime.constants import (
    WATCHED_STATUSES,
    subject_type_label,
    watched_status_label,
)
from watched_anime.database import Database
from watched_anime.models import (
    BgmSyncCandidate,
    CastItem,
    StaffItem,
    Subject,
    TagItem,
    WatchedRecord,
    WorkDetail,
    WorkListItem,
)
from watched_anime.snowflake import next_id


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class WorkInput:
    name: str
    name_cn: str
    summary: str
    image_url: str
    air_date: str
    total_episodes: int
    total_volumes: int
    score: float
    subject_type_code: int
    watched_status_code: int
    ep_status: int
    vol_status: int
    rate: float
    comment: str
    is_private: int
    tags: list[str]
    staff: list[tuple[str, str]]
    cast: list[tuple[str, str]]
    bgm_subject_id: int | None = None
    base_subject_staff: str = "[]"


@dataclass(slots=True)
class SeasonWorkInput:
    name: str
    name_cn: str
    summary: str
    image_url: str
    air_date: str
    total_episodes: int
    total_volumes: int
    score: float
    subject_type_code: int
    tags: list[str]
    bgm_subject_id: int | None = None
    base_subject_staff: str = "[]"
    staff: list[tuple[str, str]] = field(default_factory=list)
    cast: list[tuple[str, str]] = field(default_factory=list)


class WatchedRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    def count_by_status(self, status_code: int) -> int:
        row = self.db.connection.execute(
            "SELECT COUNT(*) AS total FROM watched_record "
            "WHERE watched_status_code = ? AND subject_id <> -1",
            (status_code,),
        ).fetchone()
        return int(row["total"])

    def status_counts(self) -> dict[int, int]:
        rows = self.db.connection.execute(
            "SELECT watched_status_code, COUNT(*) AS total "
            "FROM watched_record WHERE subject_id <> -1 "
            "GROUP BY watched_status_code"
        ).fetchall()
        return {int(row["watched_status_code"]): int(row["total"]) for row in rows}

    def list_by_status(
        self,
        status_code: int,
        page: int,
        page_size: int,
        *,
        search: str = "",
        sort_order: str = "desc",
    ) -> tuple[list[WorkListItem], int]:
        keyword = search.strip().lower()
        search_sql = ""
        search_params: tuple[str, ...] = ()
        if keyword:
            search_sql = (
                " AND (instr(lower(s.name), ?) > 0 "
                "OR instr(lower(s.name_cn), ?) > 0)"
            )
            search_params = (keyword, keyword)

        total_row = self.db.connection.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM watched_record w
            JOIN subject s ON s.id = w.subject_id
            WHERE w.watched_status_code = ?
              AND w.subject_id <> -1
              {search_sql}
            """,
            (status_code, *search_params),
        ).fetchone()
        total = int(total_row["total"])
        offset = max(page - 1, 0) * page_size
        direction = "ASC" if sort_order.lower() == "asc" else "DESC"
        rows = self.db.connection.execute(
            f"""
            SELECT s.id AS subject_id,
                   s.name,
                   s.name_cn,
                   s.image_url,
                   s.image_url_local,
                   s.total_episodes,
                   w.ep_status,
                   w.watched_status_code
            FROM watched_record w
            JOIN subject s ON s.id = w.subject_id
            WHERE w.watched_status_code = ?
              AND w.subject_id <> -1
              {search_sql}
            ORDER BY w.sys_update_time {direction}, s.id {direction}
            LIMIT ? OFFSET ?
            """,
            (status_code, *search_params, page_size, offset),
        ).fetchall()
        return [WorkListItem.from_row(row) for row in rows], total

    def list_season_subjects(
        self,
        page: int = 1,
        page_size: int = 30,
        *,
        search: str = "",
        sort_order: str = "desc",
    ) -> tuple[list[WorkListItem], int]:
        current_page = max(int(page), 1)
        current_page_size = min(max(int(page_size), 1), 30)
        keyword = search.strip().lower()
        search_sql = ""
        search_params: tuple[str, ...] = ()
        if keyword:
            search_sql = (
                " AND (instr(lower(s.name), ?) > 0 "
                "OR instr(lower(s.name_cn), ?) > 0)"
            )
            search_params = (keyword, keyword)
        total_row = self.db.connection.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM subject s
            LEFT JOIN watched_record w ON w.subject_id = s.id
            WHERE w.id IS NULL
              {search_sql}
            """,
            search_params,
        ).fetchone()
        total = int(total_row["total"])
        offset = (current_page - 1) * current_page_size
        direction = "ASC" if sort_order.lower() == "asc" else "DESC"
        rows = self.db.connection.execute(
            f"""
            SELECT s.id AS subject_id,
                   s.name,
                   s.name_cn,
                   s.image_url,
                   s.image_url_local,
                   s.total_episodes,
                   -1 AS ep_status,
                   -1 AS watched_status_code
            FROM subject s
            LEFT JOIN watched_record w ON w.subject_id = s.id
            WHERE w.id IS NULL
              {search_sql}
            ORDER BY s.sys_update_time {direction}, s.id {direction}
            LIMIT ? OFFSET ?
            """,
            (*search_params, current_page_size, offset),
        ).fetchall()
        return [WorkListItem.from_row(row) for row in rows], total

    def count_season_subjects(self) -> int:
        row = self.db.connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM subject s
            LEFT JOIN watched_record w ON w.subject_id = s.id
            WHERE w.id IS NULL
            """
        ).fetchone()
        return int(row["total"])

    def delete_unmarked_subjects(self, months: int = 3) -> int:
        if months < 1:
            raise ValueError("清理月数需要大于 0")
        modifier = f"-{months} months"
        with self.db.transaction() as connection:
            cutoff_row = connection.execute(
                "SELECT datetime('now', 'localtime', ?) AS cutoff",
                (modifier,),
            ).fetchone()
            cutoff = str(cutoff_row["cutoff"])
            rows = connection.execute(
                """
                SELECT s.id
                FROM subject s
                LEFT JOIN watched_record w ON w.subject_id = s.id
                WHERE w.id IS NULL
                  AND s.sys_update_time <= ?
                """,
                (cutoff,),
            ).fetchall()
            subject_ids = [int(row["id"]) for row in rows]
            for subject_id in subject_ids:
                for table in (
                    "subject_tag",
                    "subject_staff",
                    "subject_cast",
                ):
                    connection.execute(
                        f"DELETE FROM {table} WHERE subject_id = ?",
                        (subject_id,),
                    )
                connection.execute(
                    "DELETE FROM subject WHERE id = ?",
                    (subject_id,),
                )
            if subject_ids:
                connection.execute(
                    "DELETE FROM tag WHERE id NOT IN "
                    "(SELECT DISTINCT tag_id FROM subject_tag)"
                )
                connection.execute(
                    "DELETE FROM staff WHERE id NOT IN "
                    "(SELECT DISTINCT staff_id FROM subject_staff)"
                )
                connection.execute(
                    "DELETE FROM cast WHERE id NOT IN "
                    "(SELECT DISTINCT cast_id FROM subject_cast)"
                )
        if subject_ids:
            try:
                self.db.connection.execute("VACUUM")
            except sqlite3.Error as error:
                logger.warning("清理后回收数据库空间失败：%s", error)
        logger.info(
            "清理未标记作品完成：months=%d, deleted=%d",
            months,
            len(subject_ids),
        )
        return len(subject_ids)

    def get_detail(self, subject_id: int) -> WorkDetail | None:
        subject_row = self.db.connection.execute(
            "SELECT * FROM subject WHERE id = ?", (subject_id,)
        ).fetchone()
        record_row = self.db.connection.execute(
            "SELECT * FROM watched_record WHERE subject_id = ?", (subject_id,)
        ).fetchone()
        if subject_row is None:
            return None
        if record_row is None:
            record = WatchedRecord(
                id=-1,
                subject_id=subject_id,
                watched_status="",
                watched_status_code=-1,
                ep_status=-1,
                vol_status=-1,
                rate=-1.0,
                comment="",
                is_private=-1,
            )
        else:
            record = WatchedRecord.from_row(record_row)

        tag_rows = self.db.connection.execute(
            """
            SELECT t.id, t.name, COUNT(DISTINCT st2.subject_id) AS reference_count
            FROM subject_tag st
            JOIN tag t ON t.id = st.tag_id
            LEFT JOIN subject_tag st2 ON st2.tag_id = t.id
            WHERE st.subject_id = ?
            GROUP BY t.id, t.name
            ORDER BY t.name
            """,
            (subject_id,),
        ).fetchall()
        staff_rows = self.db.connection.execute(
            """
            SELECT ss.id,
                   ss.staff_id,
                   s.name,
                   ss.role
            FROM subject_staff ss
            JOIN staff s ON s.id = ss.staff_id
            WHERE ss.subject_id = ?
            ORDER BY ss.id
            """,
            (subject_id,),
        ).fetchall()
        cast_rows = self.db.connection.execute(
            """
            SELECT sc.id,
                   sc.cast_id,
                   sc.character_name,
                   c.name AS actor_name
            FROM subject_cast sc
            JOIN cast c ON c.id = sc.cast_id
            WHERE sc.subject_id = ?
            ORDER BY sc.id
            """,
            (subject_id,),
        ).fetchall()
        return WorkDetail(
            subject=Subject.from_row(subject_row),
            record=record,
            tags=[TagItem.from_row(row) for row in tag_rows],
            staff=[StaffItem.from_row(row) for row in staff_rows],
            cast=[CastItem.from_row(row) for row in cast_rows],
        )

    def create_work(self, data: WorkInput) -> int:
        subject_id = next_id()
        with self.db.transaction() as connection:
            self._insert_subject(connection, subject_id, data)
            self._insert_record(connection, subject_id, data)
            self._replace_relations(connection, subject_id, data)
        logger.info(
            "新增作品：subject_id=%s, name=%s, status=%s",
            subject_id,
            data.name,
            data.watched_status_code,
        )
        return subject_id

    def import_many(self, items: Iterable[WorkInput]) -> tuple[int, int]:
        """Insert many works in one transaction and skip existing works."""
        inserted = 0
        skipped = 0
        with self.db.transaction() as connection:
            existing = {
                self._fingerprint(
                    row["name"],
                    row["name_cn"],
                    row["air_date"],
                ): int(row["id"])
                for row in connection.execute(
                    "SELECT id, name, name_cn, air_date FROM subject"
                )
            }
            existing_bgm_ids = {
                int(row["bgm_subject_id"]): int(row["id"])
                for row in connection.execute(
                    "SELECT id, bgm_subject_id FROM subject "
                    "WHERE bgm_subject_id > 0"
                )
            }
            tag_cache = {
                row["name"]: int(row["id"])
                for row in connection.execute("SELECT id, name FROM tag")
            }
            staff_cache = {
                row["name"]: int(row["id"])
                for row in connection.execute("SELECT id, name FROM staff")
            }
            cast_cache = {
                row["name"]: int(row["id"])
                for row in connection.execute("SELECT id, name FROM cast")
            }
            for data in items:
                if (
                    data.bgm_subject_id is not None
                    and data.bgm_subject_id in existing_bgm_ids
                ):
                    skipped += 1
                    continue
                fingerprint = self._fingerprint(
                    data.name,
                    data.name_cn,
                    data.air_date,
                )
                existing_id = existing.get(fingerprint)
                if existing_id is not None:
                    skipped += 1
                    continue
                subject_id = next_id()
                self._insert_subject(connection, subject_id, data)
                self._insert_record(connection, subject_id, data)
                self._insert_relations(
                    connection,
                    subject_id,
                    data,
                    tag_cache=tag_cache,
                    staff_cache=staff_cache,
                    cast_cache=cast_cache,
                    remove_orphans=False,
                )
                if data.bgm_subject_id is not None:
                    existing_bgm_ids[data.bgm_subject_id] = subject_id
                existing[fingerprint] = subject_id
                inserted += 1
        logger.info(
            "批量写入完成：inserted=%d, rejected_existing=%d",
            inserted,
            skipped,
        )
        return inserted, skipped

    def import_season_many(
        self, items: Iterable[SeasonWorkInput]
    ) -> tuple[int, int]:
        inserted = 0
        skipped = 0
        with self.db.transaction() as connection:
            existing = {
                self._fingerprint(
                    row["name"],
                    row["name_cn"],
                    row["air_date"],
                ): int(row["id"])
                for row in connection.execute(
                    "SELECT id, name, name_cn, air_date FROM subject"
                )
            }
            existing_bgm_ids = {
                int(row["bgm_subject_id"]): int(row["id"])
                for row in connection.execute(
                    "SELECT id, bgm_subject_id FROM subject "
                    "WHERE bgm_subject_id > 0"
                )
            }
            tag_cache = {
                row["name"]: int(row["id"])
                for row in connection.execute("SELECT id, name FROM tag")
            }
            staff_cache = {
                row["name"]: int(row["id"])
                for row in connection.execute("SELECT id, name FROM staff")
            }
            cast_cache = {
                row["name"]: int(row["id"])
                for row in connection.execute("SELECT id, name FROM cast")
            }
            for data in items:
                subject_id = None
                if (
                    data.bgm_subject_id is not None
                    and data.bgm_subject_id in existing_bgm_ids
                ):
                    subject_id = existing_bgm_ids[data.bgm_subject_id]
                else:
                    fingerprint = self._fingerprint(
                        data.name,
                        data.name_cn,
                        data.air_date,
                    )
                    subject_id = existing.get(fingerprint)

                if subject_id is not None:
                    skipped += 1
                    continue

                subject_id = next_id()
                self._insert_subject(connection, subject_id, data)
                self._insert_relations(
                    connection,
                    subject_id,
                    data,
                    tag_cache=tag_cache,
                    staff_cache=staff_cache,
                    cast_cache=cast_cache,
                    remove_orphans=False,
                )
                if data.bgm_subject_id is not None:
                    existing_bgm_ids[data.bgm_subject_id] = subject_id
                existing[
                    self._fingerprint(
                        data.name,
                        data.name_cn,
                        data.air_date,
                    )
                ] = subject_id
                inserted += 1
        logger.info(
            "当季新番写入完成：inserted=%d, rejected_existing=%d",
            inserted,
            skipped,
        )
        return inserted, skipped

    def update_work(self, subject_id: int, data: WorkInput) -> None:
        with self.db.transaction() as connection:
            connection.execute(
                """
                UPDATE subject
                SET sys_update_time = datetime('now', 'localtime'),
                    sys_update_by = 'local',
                    name = ?, name_cn = ?, summary = ?,
                    image_url_local = CASE
                        WHEN TRIM(image_url) = ? THEN image_url_local
                        ELSE ''
                    END,
                    image_url = ?,
                    air_date = ?, total_episodes = ?, total_volumes = ?,
                    score = ?, subject_type = ?, subject_type_code = ?,
                    base_subject_staff = ?
                WHERE id = ?
                """,
                (
                    data.name,
                    data.name_cn,
                    data.summary,
                    data.image_url,
                    data.image_url,
                    data.air_date,
                    data.total_episodes,
                    data.total_volumes,
                    data.score,
                    subject_type_label(data.subject_type_code),
                    data.subject_type_code,
                    data.base_subject_staff,
                    subject_id,
                ),
            )
            existing = connection.execute(
                "SELECT id FROM watched_record WHERE subject_id = ?",
                (subject_id,),
            ).fetchone()
            if existing is None:
                if data.watched_status_code in WATCHED_STATUSES:
                    self._insert_record(connection, subject_id, data)
            else:
                connection.execute(
                    """
                    UPDATE watched_record
                    SET sys_update_time = datetime('now', 'localtime'),
                        sys_update_by = 'local',
                        watched_status = ?, watched_status_code = ?,
                        ep_status = ?, vol_status = ?, rate = ?,
                        comment = ?, is_private = ?
                    WHERE subject_id = ?
                    """,
                    (
                        watched_status_label(data.watched_status_code),
                        data.watched_status_code,
                        data.ep_status,
                        data.vol_status,
                        data.rate,
                        data.comment,
                        data.is_private,
                        subject_id,
                    ),
                )
            self._replace_relations(connection, subject_id, data)
        logger.info(
            "更新作品：subject_id=%s, name=%s, status=%s",
            subject_id,
            data.name,
            data.watched_status_code,
        )

    def update_subject_image_localization(
        self,
        subject_id: int,
        image_url: str,
        image_url_local: str,
        *,
        commit_image_url: bool = False,
    ) -> bool:
        url = image_url.strip()
        local_path = image_url_local.strip()
        with self.db.transaction() as connection:
            if commit_image_url:
                cursor = connection.execute(
                    """
                    UPDATE subject
                    SET sys_update_time = datetime('now', 'localtime'),
                        sys_update_by = 'local',
                        image_url = ?,
                        image_url_local = ?
                    WHERE id = ?
                    """,
                    (url, local_path, subject_id),
                )
            else:
                cursor = connection.execute(
                    """
                    UPDATE subject
                    SET sys_update_time = datetime('now', 'localtime'),
                        sys_update_by = 'local',
                        image_url_local = ?
                    WHERE id = ? AND TRIM(image_url) = ?
                    """,
                    (local_path, subject_id, url),
                )
        updated = cursor.rowcount > 0
        if updated:
            logger.info(
                "图片本地化信息已保存：subject_id=%s, image_url_local=%s",
                subject_id,
                local_path,
            )
        return updated

    def delete_work(self, subject_id: int) -> None:
        with self.db.transaction() as connection:
            for table in (
                "subject_tag",
                "subject_staff",
                "subject_cast",
                "watched_record",
            ):
                connection.execute(
                    f"DELETE FROM {table} WHERE subject_id = ?", (subject_id,)
                )
            connection.execute("DELETE FROM subject WHERE id = ?", (subject_id,))
            connection.execute(
                "DELETE FROM tag WHERE id NOT IN "
                "(SELECT DISTINCT tag_id FROM subject_tag)"
            )
            connection.execute(
                "DELETE FROM staff WHERE id NOT IN "
                "(SELECT DISTINCT staff_id FROM subject_staff)"
            )
            connection.execute(
                "DELETE FROM cast WHERE id NOT IN "
                "(SELECT DISTINCT cast_id FROM subject_cast)"
            )
        logger.warning("删除作品：subject_id=%s", subject_id)

    def increment_episode(self, subject_id: int) -> tuple[bool, str]:
        row = self.db.connection.execute(
            """
            SELECT w.ep_status, s.total_episodes
            FROM watched_record w
            JOIN subject s ON s.id = w.subject_id
            WHERE w.subject_id = ?
            """,
            (subject_id,),
        ).fetchone()
        if row is None:
            return False, "没有找到这条观看记录"
        current = int(row["ep_status"])
        total = int(row["total_episodes"])
        next_episode = max(current, 0) + 1
        if total >= 0 and next_episode > total:
            return False, "已完成全部集数"
        with self.db.transaction() as connection:
            connection.execute(
                """
                UPDATE watched_record
                SET ep_status = ?,
                    sys_update_time = datetime('now', 'localtime'),
                    sys_update_by = 'local'
                WHERE subject_id = ?
                """,
                (next_episode, subject_id),
            )
        logger.info(
            "完成集数 +1：subject_id=%s, ep_status=%s",
            subject_id,
            next_episode,
        )
        return True, ""

    def complete_work(
        self, subject_id: int, *, rate: int | None, comment: str
    ) -> None:
        with self.db.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE watched_record
                SET watched_status = ?, watched_status_code = 2,
                    rate = ?, comment = ?,
                    sys_update_time = datetime('now', 'localtime'),
                    sys_update_by = 'local'
                WHERE subject_id = ?
                """,
                (
                    watched_status_label(2),
                    rate if rate is not None else -1,
                    comment.strip(),
                    subject_id,
                ),
            )
            if cursor.rowcount == 0:
                raise ValueError("没有找到这条观看记录")
        logger.info(
            "本地作品已标记为看过：subject_id=%s, rated=%s",
            subject_id,
            rate is not None,
        )

    def _insert_record(
        self,
        connection: sqlite3.Connection,
        subject_id: int,
        data: WorkInput,
    ) -> None:
        connection.execute(
            """
            INSERT INTO watched_record (
                id, sys_create_by, sys_update_by, subject_id,
                watched_status, watched_status_code,
                ep_status, vol_status, rate, comment, is_private
            ) VALUES (?, 'local', 'local', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                next_id(),
                subject_id,
                watched_status_label(data.watched_status_code),
                data.watched_status_code,
                data.ep_status,
                data.vol_status,
                data.rate,
                data.comment,
                data.is_private,
            ),
        )

    def _insert_subject(
        self,
        connection: sqlite3.Connection,
        subject_id: int,
        data: WorkInput | SeasonWorkInput,
    ) -> None:
        connection.execute(
            """
            INSERT INTO subject (
                id, sys_create_by, sys_update_by,
                bgm_subject_id, name, name_cn, summary, image_url, air_date,
                total_episodes, total_volumes, score,
                subject_type, subject_type_code, base_subject_staff
            ) VALUES (?, 'local', 'local', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                subject_id,
                data.bgm_subject_id,
                data.name,
                data.name_cn,
                data.summary,
                data.image_url,
                data.air_date,
                data.total_episodes,
                data.total_volumes,
                data.score,
                subject_type_label(data.subject_type_code),
                data.subject_type_code,
                data.base_subject_staff,
            ),
        )

    @staticmethod
    def _fingerprint(
        name: str,
        name_cn: str,
        air_date: str,
    ) -> tuple[str, str, str]:
        return (
            name.strip(),
            name_cn.strip(),
            air_date.strip(),
        )

    def _replace_relations(
        self, connection: sqlite3.Connection, subject_id: int, data: WorkInput
    ) -> None:
        connection.execute(
            "DELETE FROM subject_tag WHERE subject_id = ?", (subject_id,)
        )
        connection.execute(
            "DELETE FROM subject_staff WHERE subject_id = ?", (subject_id,)
        )
        connection.execute(
            "DELETE FROM subject_cast WHERE subject_id = ?", (subject_id,)
        )
        self._insert_relations(
            connection,
            subject_id,
            data,
            tag_cache=None,
            staff_cache=None,
            cast_cache=None,
            remove_orphans=True,
        )

    def _insert_relations(
        self,
        connection: sqlite3.Connection,
        subject_id: int,
        data: WorkInput | SeasonWorkInput,
        *,
        tag_cache: dict[str, int] | None,
        staff_cache: dict[str, int] | None,
        cast_cache: dict[str, int] | None,
        remove_orphans: bool,
    ) -> None:
        for raw_tag in data.tags:
            name = raw_tag.strip()
            if not name:
                continue
            tag_id = tag_cache.get(name) if tag_cache is not None else None
            if tag_id is None:
                row = connection.execute(
                    "SELECT id FROM tag WHERE name = ?", (name,)
                ).fetchone()
                if row is not None:
                    tag_id = int(row["id"])
                else:
                    tag_id = next_id()
                    connection.execute(
                        "INSERT INTO tag (id, sys_create_by, sys_update_by, name) "
                        "VALUES (?, 'local', 'local', ?)",
                        (tag_id, name),
                    )
                if tag_cache is not None:
                    tag_cache[name] = int(tag_id)
            connection.execute(
                """
                INSERT OR IGNORE INTO subject_tag (
                    id, sys_create_by, sys_update_by, subject_id, tag_id
                ) VALUES (?, 'local', 'local', ?, ?)
                """,
                (next_id(), subject_id, tag_id),
            )

        for role, name in data.staff:
            role = role.strip()
            name = name.strip()
            if not role and not name:
                continue
            role = role or "制作"
            name = name or "未填写"
            staff_id = self._get_or_create_named_id(
                connection,
                "staff",
                name,
                staff_cache,
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO subject_staff (
                    id, sys_create_by, sys_update_by,
                    subject_id, staff_id, role
                ) VALUES (?, 'local', 'local', ?, ?, ?)
                """,
                (next_id(), subject_id, staff_id, role),
            )

        for character_name, actor_name in data.cast:
            character_name = character_name.strip()
            actor_name = actor_name.strip()
            if not character_name and not actor_name:
                continue
            character_name = character_name or "未填写"
            actor_name = actor_name or "未公布"
            cast_id = self._get_or_create_named_id(
                connection,
                "cast",
                actor_name,
                cast_cache,
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO subject_cast (
                    id, sys_create_by, sys_update_by,
                    subject_id, cast_id, character_name
                ) VALUES (?, 'local', 'local', ?, ?, ?)
                """,
                (
                    next_id(),
                    subject_id,
                    cast_id,
                    character_name,
                ),
            )

        if remove_orphans:
            connection.execute(
                "DELETE FROM tag WHERE id NOT IN "
                "(SELECT DISTINCT tag_id FROM subject_tag)"
            )
            connection.execute(
                "DELETE FROM staff WHERE id NOT IN "
                "(SELECT DISTINCT staff_id FROM subject_staff)"
            )
            connection.execute(
                "DELETE FROM cast WHERE id NOT IN "
                "(SELECT DISTINCT cast_id FROM subject_cast)"
            )

    @staticmethod
    def _get_or_create_named_id(
        connection: sqlite3.Connection,
        table: str,
        name: str,
        cache: dict[str, int] | None,
    ) -> int:
        if cache is not None and name in cache:
            return cache[name]
        row = connection.execute(
            f"SELECT id FROM {table} WHERE name = ?",
            (name,),
        ).fetchone()
        if row is None:
            entity_id = next_id()
            connection.execute(
                f"""
                INSERT INTO {table} (
                    id, sys_create_by, sys_update_by, name
                ) VALUES (?, 'local', 'local', ?)
                """,
                (entity_id, name),
            )
        else:
            entity_id = int(row["id"])
        if cache is not None:
            cache[name] = entity_id
        return entity_id

    def all_tags(self) -> list[TagItem]:
        rows = self.db.connection.execute(
            """
            SELECT t.id, t.name, COUNT(DISTINCT st.subject_id) AS reference_count
            FROM tag t
            LEFT JOIN subject_tag st ON st.tag_id = t.id
            GROUP BY t.id, t.name
            ORDER BY t.name
            """
        ).fetchall()
        return [TagItem.from_row(row) for row in rows]

    def list_bgm_sync_candidates(
        self, status_code: int = 3
    ) -> list[BgmSyncCandidate]:
        rows = self.db.connection.execute(
            """
            SELECT s.id AS subject_id,
                   s.bgm_subject_id,
                   s.name,
                   s.name_cn,
                   w.ep_status
            FROM watched_record w
            JOIN subject s ON s.id = w.subject_id
            WHERE w.watched_status_code = ?
            ORDER BY w.sys_update_time DESC, s.id DESC
            """,
            (status_code,),
        ).fetchall()
        candidates: list[BgmSyncCandidate] = []
        for row in rows:
            bgm_subject_id = (
                int(row["bgm_subject_id"])
                if row["bgm_subject_id"] is not None
                and int(row["bgm_subject_id"]) > 0
                else None
            )
            candidates.append(
                BgmSyncCandidate(
                    subject_id=int(row["subject_id"]),
                    bgm_subject_id=bgm_subject_id,
                    name=row["name"],
                    name_cn=row["name_cn"],
                    ep_status=int(row["ep_status"]),
                )
            )
        return candidates

    def list_tags(
        self,
        page: int,
        page_size: int,
        *,
        search: str = "",
    ) -> tuple[list[TagItem], int]:
        keyword = search.strip().lower()
        where_sql = ""
        params: tuple[str, ...] = ()
        if keyword:
            where_sql = "WHERE instr(lower(t.name), ?) > 0"
            params = (keyword,)

        total = int(
            self.db.connection.execute(
                f"SELECT COUNT(*) FROM tag t {where_sql}",
                params,
            ).fetchone()[0]
        )
        offset = max(page - 1, 0) * page_size
        rows = self.db.connection.execute(
            f"""
            SELECT t.id, t.name,
                   COUNT(DISTINCT st.subject_id) AS reference_count
            FROM tag t
            LEFT JOIN subject_tag st ON st.tag_id = t.id
            {where_sql}
            GROUP BY t.id, t.name
            ORDER BY t.name
            LIMIT ? OFFSET ?
            """,
            (*params, page_size, offset),
        ).fetchall()
        return [TagItem.from_row(row) for row in rows], total

    def find_tag_by_name(self, name: str) -> TagItem | None:
        row = self.db.connection.execute(
            """
            SELECT t.id, t.name,
                   COUNT(DISTINCT st.subject_id) AS reference_count
            FROM tag t
            LEFT JOIN subject_tag st ON st.tag_id = t.id
            WHERE t.name = ?
            GROUP BY t.id, t.name
            """,
            (name.strip(),),
        ).fetchone()
        return TagItem.from_row(row) if row is not None else None
