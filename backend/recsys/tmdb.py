"""Optional TMDB enrichment: poster, overview, runtime, director, cast, keywords.

Runs only when TMDB_API_KEY is set (v3 key or v4 read-access token).
Results are cached in <data_dir>/tmdb_cache.json so it only runs once.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

log = logging.getLogger(__name__)
API = "https://api.themoviedb.org/3"
IMG = "https://image.tmdb.org/t/p/w342"


def _session(key: str) -> tuple[requests.Session, dict]:
    s = requests.Session()
    params: dict = {}
    if key.startswith("eyJ"):  # v4 read-access token
        s.headers["Authorization"] = f"Bearer {key}"
    else:
        params["api_key"] = key
    return s, params


def _get(s: requests.Session, params: dict, path: str, **extra) -> dict | None:
    for attempt in range(4):
        try:
            r = s.get(f"{API}{path}", params={**params, **extra}, timeout=20)
            if r.status_code == 429:
                time.sleep(1 + attempt)
                continue
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            time.sleep(1 + attempt)
    return None


def _fetch_one(s, params, movie_id: int, title: str, year, tmdb_id: int | None) -> tuple[int, dict]:
    if tmdb_id is None:
        query = title.split(" (")[0]
        found = _get(s, params, "/search/movie", query=query, year=int(year) if pd.notna(year) else None)
        results = (found or {}).get("results") or []
        if not results:
            return movie_id, {}
        tmdb_id = results[0]["id"]
    d = _get(s, params, f"/movie/{tmdb_id}", append_to_response="credits,keywords,release_dates")
    if not d:
        return movie_id, {}
    crew = (d.get("credits") or {}).get("crew") or []
    cast = (d.get("credits") or {}).get("cast") or []
    kws = (d.get("keywords") or {}).get("keywords") or []
    return movie_id, {
        "tmdb_id": tmdb_id,
        "overview": d.get("overview") or "",
        "runtime": d.get("runtime") or None,
        "poster_url": f"{IMG}{d['poster_path']}" if d.get("poster_path") else None,
        "director": ", ".join(c["name"] for c in crew if c.get("job") == "Director"),
        "cast": ", ".join(c["name"] for c in cast[:5]),
        "keywords": " ".join(k["name"] for k in kws[:15]),
        "adult": bool(d.get("adult")),
        "certification": _us_cert(d.get("release_dates")),
        "sex_keywords": _sex_keywords(kws),
    }


SEX_RE = re.compile(
    r"\b(sex\w*|nud(e|ity|ism)|naked|erotic\w*|porn\w*|prostitut\w*|stripper|striptease|strip club|"
    r"brothel|orgy|seduc\w*|lust|rape|incest|adultery|infidelity|extramarital|lingerie|voyeur\w*|"
    r"gigolo|playboy|swinger\w*|threesome|one-night stand)\b", re.I)


def _sex_keywords(kws: list[dict]) -> list[str]:
    """ALL TMDB keywords (not just the first 15) that point to sexual content."""
    return [k["name"] for k in kws if SEX_RE.search(k["name"])]


def _us_cert(rd: dict | None) -> str:
    """US MPAA rating (G / PG / PG-13 / R / NC-17), preferring the theatrical release."""
    for country in (rd or {}).get("results") or []:
        if country.get("iso_3166_1") != "US":
            continue
        dates = sorted(country.get("release_dates") or [], key=lambda x: x.get("type") != 3)
        for x in dates:
            if (x.get("certification") or "").strip():
                return x["certification"].strip()
    return ""


def _fetch_rating(s, params, movie_id: int, tmdb_id: int) -> tuple[int, dict]:
    rd = _get(s, params, f"/movie/{tmdb_id}/release_dates")
    kw = _get(s, params, f"/movie/{tmdb_id}/keywords")
    if rd is None and kw is None:
        return movie_id, {}
    return movie_id, {"certification": _us_cert(rd),
                      "sex_keywords": _sex_keywords((kw or {}).get("keywords") or [])}


def enrich(movies: pd.DataFrame, links: dict[int, int], data_dir: Path) -> dict[int, dict]:
    cache_path = data_dir / "tmdb_cache.json"
    cache: dict[int, dict] = {}
    if cache_path.exists():
        cache = {int(k): v for k, v in json.loads(cache_path.read_text("utf-8")).items()}
    key = os.getenv("TMDB_API_KEY", "").strip()
    todo = movies[~movies["movie_id"].isin(cache.keys())]
    if not key:
        if not cache:
            log.info("TMDB_API_KEY not set: skipping posters/overviews (app uses generated posters).")
        return cache
    s, params = _session(key)
    _backfill_ratings(cache, s, params, cache_path)
    if todo.empty:
        return cache
    log.info("Fetching TMDB metadata for %d movies...", len(todo))
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(_fetch_one, s, params, int(r.movie_id), r.title, r.year, links.get(int(r.movie_id)))
                   for r in todo.itertuples()]
        for n, f in enumerate(futures, 1):
            mid, info = f.result()
            cache[mid] = info
            if n % 250 == 0:
                log.info("  TMDB %d/%d", n, len(todo))
                cache_path.write_text(json.dumps(cache), "utf-8")
    cache_path.write_text(json.dumps(cache), "utf-8")
    return cache


def _backfill_ratings(cache: dict[int, dict], s, params, cache_path: Path) -> None:
    """Older caches have no age rating: fetch just the certification + keywords for them."""
    todo = [(mid, v["tmdb_id"]) for mid, v in cache.items() if v.get("tmdb_id") and "certification" not in v]
    if not todo:
        return
    log.info("Fetching TMDB age ratings for %d cached movies...", len(todo))
    with ThreadPoolExecutor(max_workers=8) as pool:
        for n, (mid, info) in enumerate(pool.map(lambda t: _fetch_rating(s, params, *t), todo), 1):
            cache[mid].update(info)
            if n % 500 == 0:
                log.info("  ratings %d/%d", n, len(todo))
    cache_path.write_text(json.dumps(cache), "utf-8")
