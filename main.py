import time

# Start before importing application modules so import time is included.
_startup_started_at = time.perf_counter()

from watched_anime.app import run


if __name__ == "__main__":
    raise SystemExit(run(startup_started_at=_startup_started_at))
