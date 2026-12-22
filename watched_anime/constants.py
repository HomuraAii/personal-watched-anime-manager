from __future__ import annotations

APP_USER_AGENT = "UID@589303/personal-use_sync-collections"

SUBJECT_TYPES: dict[int, str] = {
    1: "书籍",
    2: "动画",
    3: "音乐",
    4: "游戏",
    6: "三次元",
}

# The codes come from the agreed schema; the order here is the sidebar order.
WATCHED_STATUSES: dict[int, str] = {
    1: "想看",
    2: "看过",
    3: "在看",
    4: "搁置",
    5: "抛弃",
}

SUBJECT_TYPE_BY_LABEL = {label: code for code, label in SUBJECT_TYPES.items()}
WATCHED_STATUS_BY_LABEL = {label: code for code, label in WATCHED_STATUSES.items()}


def subject_type_label(code: int) -> str:
    return SUBJECT_TYPES.get(code, "")


def watched_status_label(code: int) -> str:
    return WATCHED_STATUSES.get(code, "")
