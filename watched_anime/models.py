from __future__ import annotations

from dataclasses import dataclass, field


def _number(value: object) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return -1.0


def _integer(value: object) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1


def _optional_positive_integer(value: object) -> int | None:
    number = _integer(value)
    return number if number > 0 else None


def display_work_title(name: str, name_cn: str) -> str:
    parts = [part.strip() for part in (name_cn, name) if part.strip()]
    return "/".join(parts) if parts else "未命名作品"


@dataclass(slots=True)
class Subject:
    id: int
    bgm_subject_id: int | None
    name: str
    name_cn: str
    summary: str
    image_url: str
    image_url_local: str
    air_date: str
    total_episodes: int
    total_volumes: int
    score: float
    subject_type: str
    subject_type_code: int
    base_subject_staff: str

    @classmethod
    def from_row(cls, row: object) -> "Subject":
        return cls(
            id=int(row["id"]),
            bgm_subject_id=_optional_positive_integer(row["bgm_subject_id"]),
            name=row["name"],
            name_cn=row["name_cn"],
            summary=row["summary"],
            image_url=row["image_url"],
            image_url_local=row["image_url_local"] if "image_url_local" in row.keys() else "",
            air_date=row["air_date"],
            total_episodes=_integer(row["total_episodes"]),
            total_volumes=_integer(row["total_volumes"]),
            score=_number(row["score"]),
            subject_type=row["subject_type"],
            subject_type_code=_integer(row["subject_type_code"]),
            base_subject_staff=(
                row["base_subject_staff"]
                if "base_subject_staff" in row.keys()
                else "[]"
            ),
        )


@dataclass(slots=True)
class WatchedRecord:
    id: int
    subject_id: int
    watched_status: str
    watched_status_code: int
    ep_status: int
    vol_status: int
    rate: float
    comment: str
    is_private: int

    @classmethod
    def from_row(cls, row: object) -> "WatchedRecord":
        return cls(
            id=int(row["id"]),
            subject_id=int(row["subject_id"]),
            watched_status=row["watched_status"],
            watched_status_code=_integer(row["watched_status_code"]),
            ep_status=_integer(row["ep_status"]),
            vol_status=_integer(row["vol_status"]),
            rate=_number(row["rate"]),
            comment=row["comment"],
            is_private=_integer(row["is_private"]),
        )


@dataclass(slots=True)
class WorkListItem:
    subject_id: int
    name: str
    name_cn: str
    image_url: str
    image_url_local: str
    total_episodes: int
    ep_status: int
    watched_status_code: int

    @property
    def display_title(self) -> str:
        return display_work_title(self.name, self.name_cn)

    @classmethod
    def from_row(cls, row: object) -> "WorkListItem":
        return cls(
            subject_id=int(row["subject_id"]),
            name=row["name"],
            name_cn=row["name_cn"],
            image_url=row["image_url"],
            image_url_local=row["image_url_local"] if "image_url_local" in row.keys() else "",
            total_episodes=_integer(row["total_episodes"]),
            ep_status=_integer(row["ep_status"]),
            watched_status_code=_integer(row["watched_status_code"]),
        )


@dataclass(slots=True)
class TagItem:
    id: int
    name: str
    reference_count: int

    @classmethod
    def from_row(cls, row: object) -> "TagItem":
        return cls(
            id=int(row["id"]),
            name=row["name"],
            reference_count=int(row["reference_count"]),
        )


@dataclass(slots=True)
class StaffItem:
    id: int
    staff_id: int
    name: str
    role: str

    @classmethod
    def from_row(cls, row: object) -> "StaffItem":
        return cls(
            id=int(row["id"]),
            staff_id=_integer(row["staff_id"]),
            name=row["name"],
            role=row["role"],
        )


@dataclass(slots=True)
class CastItem:
    id: int
    cast_id: int
    character_name: str
    actor_name: str

    @classmethod
    def from_row(cls, row: object) -> "CastItem":
        return cls(
            id=int(row["id"]),
            cast_id=_integer(row["cast_id"]),
            character_name=row["character_name"],
            actor_name=row["actor_name"],
        )


@dataclass(slots=True)
class WorkDetail:
    subject: Subject
    record: WatchedRecord
    tags: list[TagItem] = field(default_factory=list)
    staff: list[StaffItem] = field(default_factory=list)
    cast: list[CastItem] = field(default_factory=list)


@dataclass(slots=True)
class BgmSyncCandidate:
    subject_id: int
    bgm_subject_id: int | None
    name: str
    name_cn: str
    ep_status: int

    @property
    def display_title(self) -> str:
        return display_work_title(self.name, self.name_cn)
