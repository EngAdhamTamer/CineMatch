"""Download every TMDB poster once, so the site works without internet (e.g. a live demo).

    docker compose run --rm trainer python -m recsys.posters
    docker compose restart backend

Posters go to $POSTERS_DIR (default /data/posters, on the shared "modeldata" volume) with the
same path as on TMDB: https://image.tmdb.org/t/p/w342/abc.jpg -> /data/posters/w342/abc.jpg.
Nginx serves that folder at /posters/, and the API points poster_url there for every poster
that has been downloaded. Posters that are missing keep their TMDB URL. Re-running only
downloads what is missing.
"""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

TMDB_PREFIX = "https://image.tmdb.org/t/p/"
POSTERS_DIR = Path(os.getenv("POSTERS_DIR", "/data/posters"))
ARTIFACTS_DIR = Path(os.getenv("ARTIFACTS_DIR", "/data/artifacts"))


def local_path(url: str) -> Path | None:
    """TMDB poster URL -> file under POSTERS_DIR, or None for any other URL."""
    if not url or not url.startswith(TMDB_PREFIX):
        return None
    rel = url[len(TMDB_PREFIX):]
    if ".." in rel or rel.startswith("/"):
        return None
    return POSTERS_DIR / rel


def _download(url: str) -> str:
    dest = local_path(url)
    if dest is None:
        return "skipped"
    if dest.is_file() and dest.stat().st_size > 0:
        return "cached"
    try:
        r = requests.get(url, timeout=20)
        r.raise_for_status()
    except requests.RequestException:
        return "failed"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(r.content)
    tmp.replace(dest)
    return "downloaded"


def main() -> None:
    movies = json.loads((ARTIFACTS_DIR / "movies.json").read_text("utf-8"))
    urls = sorted({m["poster_url"] for m in movies if (m.get("poster_url") or "").startswith(TMDB_PREFIX)})
    print(f"{len(urls)} posters -> {POSTERS_DIR}", flush=True)
    counts: dict[str, int] = {}
    with ThreadPoolExecutor(max_workers=16) as pool:
        for i, status in enumerate(pool.map(_download, urls), 1):
            counts[status] = counts.get(status, 0) + 1
            if i % 500 == 0:
                print(f"  {i}/{len(urls)}", flush=True)
    print("done:", ", ".join(f"{k} {v}" for k, v in sorted(counts.items())), flush=True)
    if counts.get("failed"):
        print("Some posters failed: run the command again to retry them.", flush=True)


if __name__ == "__main__":
    main()
