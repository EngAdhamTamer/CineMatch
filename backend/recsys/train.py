"""Train CineMatch: download data, (optionally) enrich with TMDB, evaluate + tune the
hybrid weights, then fit the production models on all data and save the artifacts.

    python -m recsys.train                 # skip anything already built
    python -m recsys.train --force         # rebuild everything
    python -m recsys.train --retrain       # refit models (adds web-app ratings), keep evaluation
"""
from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path

import numpy as np
import pandas as pd

from .data import ensure_datasets, load_extras, load_ml1m
from .engine import CineMatchEngine
from .evaluate import evaluate
from .hybrid import DEFAULT_WEIGHTS
from .tmdb import enrich
from .tmdb_import import import_movies

log = logging.getLogger("recsys.train")
APP_USER_OFFSET = 1_000_000  # web-app user ids are shifted so they never clash with MovieLens ids


def is_family_friendly(meta: dict, genres: str, year: int | None) -> bool:
    """No sexual content: US rating G, or PG (PG before 1985 could still include nudity, so only
    children's / animated films then), and no TMDB keyword about sex or nudity. Unrated films
    count only if they are children's films."""
    if meta.get("adult") or meta.get("sex_keywords"):
        return False
    g = genres.split("|")
    kids = "Children's" in g or "Animation" in g
    cert = meta.get("certification") or ""
    if cert == "G":
        return True
    if cert == "PG":
        return kids or (year is not None and year >= 1985)
    return not cert and "Children's" in g and "Horror" not in g


def load_app_data(db_url: str | None):
    """Ratings + profiles of web-app users from the app database (optional)."""
    if not db_url:
        return None, None, None
    try:
        from sqlalchemy import create_engine, text
        eng = create_engine(db_url)
        with eng.connect() as c:
            users = pd.read_sql(text("SELECT id, gender, age, occupation FROM users"), c)
            ratings = pd.read_sql(text("SELECT user_id, movie_id, rating FROM ratings"), c)
            movies = pd.read_sql(text("SELECT id AS movie_id, title, year, genres FROM movies WHERE is_new"), c)
    except Exception as exc:
        log.info("No app database data used (%s)", exc.__class__.__name__)
        return None, None, None
    users = users.rename(columns={"id": "user_id"})
    users["user_id"] += APP_USER_OFFSET
    ratings["user_id"] += APP_USER_OFFSET
    ratings["timestamp"] = 0
    log.info("Including %d ratings from %d web-app users, %d added movies",
             len(ratings), ratings["user_id"].nunique(), len(movies))
    return users, ratings, movies


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.getenv("DATA_DIR", "data"))
    ap.add_argument("--artifacts-dir", default=os.getenv("ARTIFACTS_DIR", "artifacts"))
    ap.add_argument("--force", action="store_true", help="re-run evaluation and retrain")
    ap.add_argument("--retrain", action="store_true", help="retrain models, keep existing evaluation")
    ap.add_argument("--skip-eval", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    data_dir, art = Path(args.data_dir), Path(args.artifacts_dir)
    art.mkdir(parents=True, exist_ok=True)
    model_path, eval_path = art / "model.joblib", art / "evaluation.json"
    if model_path.exists() and not (args.force or args.retrain):
        log.info("Artifacts already exist in %s - nothing to do (use --force or --retrain).", art)
        return

    ensure_datasets(data_dir)
    movies, users, ratings = load_ml1m(data_dir)
    tags, links = load_extras(data_dir)
    tmdb = enrich(movies, links, data_dir)
    log.info("MovieLens 1M: %d users, %d movies, %d ratings", len(users), len(movies), len(ratings))

    if args.skip_eval:
        weights = json.loads(eval_path.read_text())["weights"] if eval_path.exists() else DEFAULT_WEIGHTS
    elif eval_path.exists() and not args.force:
        weights = json.loads(eval_path.read_text())["weights"]
    else:
        result = evaluate(movies, users, ratings, tags, tmdb)
        eval_path.write_text(json.dumps(result, indent=2))
        weights = result["weights"]

    app_users, app_ratings, app_movies = load_app_data(os.getenv("DATABASE_URL"))
    all_movies, all_users, all_ratings = movies, users, ratings
    if app_users is not None and len(app_ratings):
        all_users = pd.concat([users, app_users], ignore_index=True)
        all_ratings = pd.concat([ratings, app_ratings], ignore_index=True)
    if app_movies is not None and len(app_movies):
        all_movies = pd.concat([movies, app_movies], ignore_index=True).drop_duplicates("movie_id")

    # Cold-start catalogue extension: post-2000 + Egyptian movies from TMDB (not in MovieLens, no ratings)
    # TMDB ids of movies already in MovieLens 1M (links also covers newer ml-latest-small movies)
    ml_ids = set(movies["movie_id"].astype(int))
    known = {int(t) for m, t in links.items() if m in ml_ids} | {int(v["tmdb_id"]) for v in tmdb.values() if v.get("tmdb_id")}
    imported = import_movies(data_dir, known)
    meta_all = {**tmdb, **{m["movie_id"]: m for m in imported}}
    if imported:
        extra = pd.DataFrame([{k: m[k] for k in ("movie_id", "title", "year", "genres")} for m in imported])
        all_movies = pd.concat([all_movies, extra], ignore_index=True).drop_duplicates("movie_id")
    prior = {m["movie_id"]: (m["vote_average"] / 2, m["vote_count"]) for m in imported if m.get("vote_count")}

    log.info("Training production models on all data (%d movies)...", len(all_movies))
    eng = CineMatchEngine.build(all_movies, all_users, all_ratings, tags, meta_all, weights, prior_quality=prior)
    eng.mark_cold([m["movie_id"] for m in imported], explore=False)
    if app_movies is not None and len(app_movies):
        eng.mark_cold(app_movies["movie_id"], explore=True)  # added by an admin -> exploration boost
    tmp = model_path.with_suffix(".tmp")
    eng.save(tmp)
    tmp.replace(model_path)

    catalogue = []
    for i, mid in enumerate(eng.movie_ids):
        meta = meta_all.get(int(mid)) or {}
        catalogue.append({
            "id": int(mid), "title": eng.titles[i],
            "year": None if np.isnan(eng.years[i]) else int(eng.years[i]),
            "genres": eng.genre_str[i],
            "overview": meta.get("overview") or "", "poster_url": meta.get("poster_url"),
            "director": (meta.get("director") or "")[:300], "cast": (meta.get("cast") or "")[:500],
            "runtime": meta.get("runtime"), "tags": tags.get(int(mid), "")[:300],
            "avg_rating": None if np.isnan(eng.means[i]) else round(float(eng.means[i]), 3),
            "num_ratings": int(eng.counts[i]),
            "certification": (meta.get("certification") or "")[:10],
            "collection": meta.get("collection") or "",
            "family_friendly": is_family_friendly(meta, eng.genre_str[i],
                                                  None if np.isnan(eng.years[i]) else int(eng.years[i])),
        })
    (art / "movies.json").write_text(json.dumps(catalogue))

    # A ready-made "returning user" for the live demo: copy of a real MovieLens user's
    # 40 most recent ratings + demographics (the web app seeds it as the demo account).
    src = int(os.getenv("DEMO_SOURCE_USER", "10"))
    u = users[users["user_id"] == src].iloc[0]
    mine = ratings[ratings["user_id"] == src].nlargest(40, "timestamp")
    liked = mine[mine["rating"] >= 4].merge(movies, on="movie_id")["genres"].str.split("|").explode()
    (art / "demo_user.json").write_text(json.dumps({
        "source_user": src, "gender": u.gender, "age": int(u.age), "occupation": int(u.occupation),
        "favorite_genres": liked.value_counts().index[:3].tolist(),
        "ratings": [[int(m), int(r)] for m, r in zip(mine["movie_id"], mine["rating"])],
    }))
    log.info("Saved %s, movies.json (%d movies) and demo_user.json", model_path, len(catalogue))


if __name__ == "__main__":
    main()
