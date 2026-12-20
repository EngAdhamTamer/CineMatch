"""Keyless enrichment from Wikipedia: poster, short summary, director and stars.

For every movie we try the article titles "<Title> (<Year> film)", "<Title> (film)"
and "<Title>" (accepted only if the article is about a film from that year).
Uses the public MediaWiki API in batches; results are cached in
<data_dir>/wiki_cache.json so the lookup only runs once.
Disable with WIKIPEDIA_ENRICH=0.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path

import pandas as pd
import requests

log = logging.getLogger(__name__)
API = "https://en.wikipedia.org/w/api.php"
UA = "CineMatch-course-project/1.0 (educational movie recommender)"
_NAME = r"[A-Z][\w.'\-]+(?: [A-Z][\w.'\-]+){0,3}"


def _session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = UA
    return s


def _api(s: requests.Session, **params) -> dict:
    params = {"action": "query", "format": "json", "formatversion": 2, **params}
    for attempt in range(5):
        try:
            r = s.get(API, params=params, timeout=30)
            if r.status_code == 429:
                time.sleep(2 + attempt * 2)
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            time.sleep(1 + attempt)
    return {}


def _resolve(s, titles: list[str], **extra) -> dict[str, dict]:
    """requested title -> page dict (follows normalisation and redirects)."""
    data = _api(s, titles="|".join(titles), redirects=1, **extra).get("query", {})
    alias = {}
    for key in ("normalized", "redirects"):
        for m in data.get(key, []):
            alias[m["from"]] = m["to"]
    pages = {p["title"]: p for p in data.get("pages", []) if not p.get("missing") and not p.get("invalid")}
    out = {}
    for t in titles:
        final = t
        for _ in range(3):
            final = alias.get(final, final)
        if final in pages:
            out[t] = pages[final]
    return out


def _main_title(title: str) -> str:
    return title.split(" (")[0].strip()


def _is_film_of_year(page: dict, year) -> bool:
    text = f"{page.get('description', '')} {page.get('extract', '')[:300]}".lower()
    if "film" not in text and "movie" not in text:
        return False
    if pd.isna(year):
        return True
    y = int(year)
    return any(str(v) in text for v in (y - 1, y, y + 1))


def _people(extract: str) -> tuple[str, str]:
    director = ""
    m = re.search(rf"directed by ({_NAME}(?:(?:,| and) {_NAME})?)", extract)
    if m:
        director = re.sub(r" and ", ", ", m.group(1))
    cast = ""
    m = re.search(r"(?:[Ss]tars|starring|[Ii]t stars) (.+?)(?:\.|;| as | in the| with a | who )", extract)
    if m:
        names = re.findall(_NAME, m.group(1))
        cast = ", ".join(dict.fromkeys(n for n in names if n not in {"The", "It"}))[:300]
    return director, ", ".join(cast.split(", ")[:5])


def enrich(movies: pd.DataFrame, data_dir: Path) -> dict[int, dict]:
    cache_path = data_dir / "wiki_cache.json"
    cache: dict[int, dict] = {}
    if cache_path.exists():
        cache = {int(k): v for k, v in json.loads(cache_path.read_text("utf-8")).items()}
    if os.getenv("WIKIPEDIA_ENRICH", "1") == "0":
        return cache
    todo = movies[~movies["movie_id"].isin(cache.keys())]
    if todo.empty:
        return cache
    log.info("Looking up %d movies on Wikipedia (posters + summaries)...", len(todo))
    s = _session()
    found: dict[int, dict] = {}
    remaining = list(todo.itertuples())

    # 1) "<Title> (<Year> film)"  2) "<Title> (film)"  3) "<Title>" -- later rounds need a year check
    for rnd in range(3):
        cand = {}
        for r in remaining:
            base = _main_title(r.title)
            if rnd == 0 and pd.notna(r.year):
                cand[f"{base} ({int(r.year)} film)"] = r
            elif rnd == 1:
                cand[f"{base} (film)"] = r
            elif rnd == 2:
                cand[base] = r
        titles = list(cand)
        for i in range(0, len(titles), 50):
            chunk = titles[i:i + 50]
            pages = _resolve(s, chunk, prop="pageprops|description", ppprop="page_image|page_image_free|disambiguation")
            for t, p in pages.items():
                r = cand[t]
                if r.movie_id in found or "disambiguation" in (p.get("pageprops") or {}):
                    continue
                if rnd > 0 and not _is_film_of_year(p, r.year):
                    continue
                found[r.movie_id] = {"wiki_title": p["title"], "description": p.get("description", ""),
                                     "image": (p.get("pageprops") or {}).get("page_image")}
        remaining = [r for r in remaining if r.movie_id not in found]
        log.info("  Wikipedia round %d: %d matched, %d left", rnd + 1, len(found), len(remaining))

    # summaries (extracts API allows 20 pages per request)
    by_title = {v["wiki_title"]: mid for mid, v in found.items()}
    wt = list(by_title)
    for i in range(0, len(wt), 20):
        pages = _resolve(s, wt[i:i + 20], prop="extracts", exintro=1, explaintext=1, exsentences=4, exlimit=20)
        for t, p in pages.items():
            found[by_title[t]]["extract"] = (p.get("extract") or "").strip()

    # poster urls (imageinfo, 50 files per request)
    files = {f"File:{v['image']}": mid for mid, v in found.items() if v.get("image")}
    ft = list(files)
    for i in range(0, len(ft), 50):
        data = _api(s, titles="|".join(ft[i:i + 50]), prop="imageinfo", iiprop="url", iiurlwidth=342)
        q = data.get("query", {})
        alias = {m["from"]: m["to"] for m in q.get("normalized", [])}
        back = {alias.get(t, t): files[t] for t in ft[i:i + 50]}
        for p in q.get("pages", []):
            info = (p.get("imageinfo") or [{}])[0]
            url = info.get("thumburl") or info.get("url")
            if url and p["title"] in back:
                found[back[p["title"]]]["poster_url"] = url.split("?")[0]

    for r in todo.itertuples():
        v = found.get(r.movie_id)
        if not v:
            cache[int(r.movie_id)] = {}
            continue
        extract = v.get("extract", "")
        director, cast = _people(extract)
        cache[int(r.movie_id)] = {"overview": extract, "poster_url": v.get("poster_url"),
                                  "director": director, "cast": cast, "wiki_title": v["wiki_title"]}
    cache_path.write_text(json.dumps(cache), "utf-8")
    n_poster = sum(1 for v in cache.values() if v.get("poster_url"))
    log.info("Wikipedia: %d/%d movies matched, %d with posters", sum(1 for v in cache.values() if v),
             len(cache), n_poster)
    return cache
