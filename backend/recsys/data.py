"""Download and load MovieLens 1M (+ tags/links from ml-latest-small)."""
from __future__ import annotations

import io
import logging
import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from .constants import GENRES, GENRE_INDEX

log = logging.getLogger(__name__)

ML1M_URL = "https://files.grouplens.org/datasets/movielens/ml-1m.zip"
ML_SMALL_URL = "https://files.grouplens.org/datasets/movielens/ml-latest-small.zip"

_ARTICLES = ("The", "A", "An", "Les", "La", "Le", "L'", "Il", "Das", "Der", "Die", "El", "Los", "Las")
_TITLE_RE = re.compile(r"^(.*) \((\d{4})\)\s*$")


def _download_zip(url: str, dest: Path) -> None:
    local = dest / url.rsplit("/", 1)[-1]
    if local.exists():  # zip placed by hand (offline servers / blocked networks)
        log.info("Extracting %s", local)
        with zipfile.ZipFile(local) as zf:
            zf.extractall(dest)
        return
    log.info("Downloading %s", url)
    resp = requests.get(url, timeout=120)
    resp.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        zf.extractall(dest)


def ensure_datasets(data_dir: Path) -> None:
    """Download ml-1m (required) and ml-latest-small (optional extras) if missing."""
    data_dir.mkdir(parents=True, exist_ok=True)
    if not (data_dir / "ml-1m" / "ratings.dat").exists():
        _download_zip(ML1M_URL, data_dir)
    if not (data_dir / "ml-latest-small" / "tags.csv").exists():
        try:
            _download_zip(ML_SMALL_URL, data_dir)
        except Exception as exc:  # extras are optional
            log.warning("Could not download ml-latest-small (tags/links): %s", exc)


def clean_title(raw: str) -> tuple[str, int | None]:
    """'American President, The (1995)' -> ('The American President', 1995)."""
    m = _TITLE_RE.match(raw.strip())
    title, year = (m.group(1), int(m.group(2))) if m else (raw.strip(), None)
    # Split off an alternative title in parentheses: "City of Lost Children, The (Cité ...)"
    main, sep, rest = title.partition(" (")
    for art in _ARTICLES:
        suffix = f", {art}"
        if main.endswith(suffix):
            main = f"{art}{'' if art.endswith(chr(39)) else ' '}{main[: -len(suffix)]}"
            break
    return (main + sep + rest if sep else main), year


def load_ml1m(data_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    base = data_dir / "ml-1m"
    movies = pd.read_csv(base / "movies.dat", sep="::", engine="python", encoding="latin-1",
                         names=["movie_id", "raw_title", "genres"])
    users = pd.read_csv(base / "users.dat", sep="::", engine="python",
                        names=["user_id", "gender", "age", "occupation", "zip"])
    ratings = pd.read_csv(base / "ratings.dat", sep="::", engine="python",
                          names=["user_id", "movie_id", "rating", "timestamp"])
    parsed = movies["raw_title"].map(clean_title)
    movies["title"] = parsed.map(lambda t: t[0])
    movies["year"] = parsed.map(lambda t: t[1]).astype("Int64")
    return movies, users, ratings


def load_extras(data_dir: Path) -> tuple[dict[int, str], dict[int, int]]:
    """Return ({movie_id: 'tag tag ...'}, {movie_id: tmdb_id}) from ml-latest-small.

    MovieLens keeps movie ids stable across releases, so ids match ml-1m.
    """
    base = data_dir / "ml-latest-small"
    tags: dict[int, str] = {}
    links: dict[int, int] = {}
    if (base / "tags.csv").exists():
        t = pd.read_csv(base / "tags.csv")
        t["tag"] = t["tag"].astype(str).str.lower().str.strip()
        tags = t.groupby("movieId")["tag"].apply(lambda s: " ".join(sorted(set(s)))).to_dict()
    if (base / "links.csv").exists():
        lk = pd.read_csv(base / "links.csv").dropna(subset=["tmdbId"])
        links = dict(zip(lk["movieId"].astype(int), lk["tmdbId"].astype(int)))
    return tags, links


def genre_matrix(genre_strings: list[str]) -> np.ndarray:
    g = np.zeros((len(genre_strings), len(GENRES)), dtype=np.float32)
    for i, s in enumerate(genre_strings):
        for name in str(s).split("|"):
            j = GENRE_INDEX.get(name)
            if j is not None:
                g[i, j] = 1.0
    return g
