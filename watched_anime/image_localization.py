from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from watched_anime.database import PROJECT_ROOT


IMAGE_ROOT = PROJECT_ROOT / "img"
DOWNLOAD_TIMEOUT_SECONDS = 30
INVALID_NAME_CHARS = '<>:"/\\|?*'


def sanitize_name(name: str) -> str:
    cleaned = "".join(
        "_" if (ch in INVALID_NAME_CHARS or ord(ch) < 32) else ch
        for ch in name
    )
    cleaned = cleaned.rstrip(" .")
    return cleaned or "unnamed"


def image_extension(url: str) -> str:
    suffix = Path(urlsplit(url).path).suffix.lower()
    if suffix and len(suffix) <= 6 and suffix[1:].isalnum():
        return suffix
    return ".jpg"


def image_target(
    subject_id: int,
    name: str,
    image_url: str,
) -> tuple[Path, str]:
    folder = IMAGE_ROOT / f"img-{subject_id}-{sanitize_name(name)}"
    target = folder / f"cover{image_extension(image_url)}"
    relative = target.relative_to(PROJECT_ROOT).as_posix()
    return target, relative
