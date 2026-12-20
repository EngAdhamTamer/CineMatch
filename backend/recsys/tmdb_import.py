"""Import movies that are NOT in MovieLens 1M from TMDB: well-known films released after 2000 and
Egyptian films. Nobody has rated them, so they enter the system as cold-start items: the hybrid
recommends them with the content-based + knowledge-based models only (item cold start).

Only movies with a poster AND an overview are kept. Results are cached in
<data_dir>/tmdb_import.json, so the TMDB calls only happen once.

    TMDB_IMPORT_RECENT=400   how many post-2000 movies (by TMDB vote count)
    TMDB_IMPORT_EGYPT=200    how many Egyptian movies (origin country EG, by vote count)
"""
from __future__ import annotations

import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .tmdb import IMG, _get, _session, _sex_keywords, _us_cert

log = logging.getLogger(__name__)
ID_OFFSET = 2_000_000  # CineMatch id = ID_OFFSET + TMDB id (MovieLens ids < 4,000, admin ids < ID_OFFSET)

TMDB_TO_ML = {
    "Action": "Action", "Adventure": "Adventure", "Animation": "Animation", "Comedy": "Comedy",
    "Crime": "Crime", "Documentary": "Documentary", "Drama": "Drama", "Family": "Children's",
    "Fantasy": "Fantasy", "Horror": "Horror", "Music": "Musical", "Mystery": "Mystery",
    "Romance": "Romance", "Science Fiction": "Sci-Fi", "Thriller": "Thriller", "War": "War",
    "Western": "Western", "History": "Drama",
}


def _discover(s, params, n: int, **filters) -> list[int]:
    ids: list[int] = []
    page = 1
    while len(ids) < n * 1.3 and page <= 40:  # fetch extra: some get dropped (no poster / overview)
        d = _get(s, params, "/discover/movie", page=page, include_adult="false",
                 sort_by="vote_count.desc", **filters)
        results = (d or {}).get("results") or []
        if not results:
            break
        ids += [r["id"] for r in results if not r.get("adult")]
        page += 1
    return ids


def _details(s, params, tmdb_id: int) -> dict | None:
    d = _get(s, params, f"/movie/{tmdb_id}", append_to_response="credits,keywords,release_dates",
             language="en-US")
    if not d or d.get("adult"):
        return None
    overview = (d.get("overview") or "").strip()
    if not overview:  # Egyptian films often only have an Arabic overview
        ar = _get(s, params, f"/movie/{tmdb_id}", language="ar-EG")
        overview = ((ar or {}).get("overview") or "").strip()
    if not overview or not d.get("poster_path") or not (d.get("release_date") or "")[:4].isdigit():
        return None
    genres = []
    for g in d.get("genres") or []:
        ml = TMDB_TO_ML.get(g["name"])
        if ml and ml not in genres:
            genres.append(ml)
    title = d.get("title") or d.get("original_title") or ""
    if d.get("original_language") == "ar" and d.get("original_title") and d["original_title"] != title:
        title = f"{title} ({d['original_title']})"
    crew = (d.get("credits") or {}).get("crew") or []
    cast = (d.get("credits") or {}).get("cast") or []
    kws = (d.get("keywords") or {}).get("keywords") or []
    return {
        "tmdb_id": tmdb_id, "title": title, "year": int(d["release_date"][:4]),
        "genres": "|".join(genres or ["Drama"]),
        "overview": overview, "runtime": d.get("runtime") or None,
        "poster_url": f"{IMG}{d['poster_path']}",
        "director": ", ".join(c["name"] for c in crew if c.get("job") == "Director"),
        "cast": ", ".join(c["name"] for c in cast[:5]),
        "keywords": " ".join(k["name"] for k in kws[:15]),
        "adult": False, "certification": _us_cert(d.get("release_dates")),
        "sex_keywords": _sex_keywords(kws),
        "vote_average": d.get("vote_average") or 0.0, "vote_count": d.get("vote_count") or 0,
        "origin": d.get("origin_country") or [],
    }


def import_movies(data_dir: Path, known_tmdb_ids: set[int]) -> list[dict]:
    """Return a list of movie dicts (id, title, year, genres, collection, + TMDB metadata)."""
    key = os.getenv("TMDB_API_KEY", "").strip()
    n_recent = int(os.getenv("TMDB_IMPORT_RECENT", "400"))
    n_egypt = int(os.getenv("TMDB_IMPORT_EGYPT", "200"))
    cache_path = data_dir / "tmdb_import.json"
    cache = json.loads(cache_path.read_text("utf-8")) if cache_path.exists() else {}
    if not key or (n_recent <= 0 and n_egypt <= 0):
        return _select(cache, known_tmdb_ids, n_recent, n_egypt)

    s, params = _session(key)
    lists = cache.get("lists") or {}
    if len(lists.get("recent", [])) < n_recent or len(lists.get("egypt", [])) < n_egypt:
        log.info("Discovering post-2000 and Egyptian movies on TMDB...")
        lists = {
            "recent": _discover(s, params, n_recent, **{"primary_release_date.gte": "2001-01-01",
                                                        "vote_count.gte": 300}),
            "egypt": _discover(s, params, n_egypt, with_origin_country="EG"),
        }
    movies: dict[str, dict | None] = cache.get("movies") or {}
    todo = [i for i in dict.fromkeys(lists["recent"] + lists["egypt"])
            if str(i) not in movies and i not in known_tmdb_ids]
    if todo:
        log.info("Fetching TMDB details for %d new movies...", len(todo))
        with ThreadPoolExecutor(max_workers=8) as pool:
            for tid, info in zip(todo, pool.map(lambda t: _details(s, params, t), todo)):
                movies[str(tid)] = info
    cache = {"lists": lists, "movies": movies}
    cache_path.write_text(json.dumps(cache, ensure_ascii=False), "utf-8")
    return _select(cache, known_tmdb_ids, n_recent, n_egypt)


def _select(cache: dict, known: set[int], n_recent: int, n_egypt: int) -> list[dict]:
    lists, movies = cache.get("lists") or {}, cache.get("movies") or {}
    out: dict[int, dict] = {}
    for collection, n in (("egyptian", n_egypt), ("recent", n_recent)):
        picked = 0
        for tid in lists.get("egypt" if collection == "egyptian" else "recent", []):
            m = movies.get(str(tid))
            if picked >= n or not m or tid in known or ID_OFFSET + tid in out:
                continue
            out[ID_OFFSET + tid] = {**m, "movie_id": ID_OFFSET + tid, "collection": collection}
            picked += 1
    if out:
        log.info("TMDB import: %d Egyptian + %d post-2000 movies",
                 sum(m["collection"] == "egyptian" for m in out.values()),
                 sum(m["collection"] == "recent" for m in out.values()))
    return list(out.values())
