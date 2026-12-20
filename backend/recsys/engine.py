"""CineMatch engine: holds the catalogue + the five fitted models and serves recommendations."""
from __future__ import annotations

import logging
import re
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from .constants import (AGE_GROUPS, APPROACH_LABELS, APPROACHES, GENRES, MIN_SUPPORT,
                        OCCUPATIONS)
from .data import genre_matrix
from .hybrid import DEFAULT_WEIGHTS, STAGE_INFO, combine, stage_for
from .models.collaborative import ItemKNN
from .models.content import ContentModel
from .models.demographic import DemographicModel
from .models.knowledge import Constraints, KnowledgeModel
from .models.mf import ALSMF, ImplicitALS

log = logging.getLogger(__name__)
BAYES_M = 25  # prior strength for the catalogue-wide Bayesian average rating


def _tok(prefix: str, name: str) -> str:
    return prefix + re.sub(r"[^a-z0-9]+", "", name.lower())


def movie_doc(title: str, year, genres: str, tags: str = "", meta: dict | None = None) -> str:
    meta = meta or {}
    parts = []
    for g in str(genres).split("|"):
        if g:
            parts += [_tok("g_", g)] * 3
    if year and not pd.isna(year):
        parts += [f"decade_{int(year) // 10 * 10}s"] * 2
    parts.append(re.sub(r"\(.*?\)", "", title))
    parts.append(tags or "")
    parts.append(meta.get("overview") or "")
    parts.append(meta.get("keywords") or "")
    for d in (meta.get("director") or "").split(", "):
        if d:
            parts += [_tok("dir_", d)] * 2
    for c in (meta.get("cast") or "").split(", "):
        if c:
            parts.append(_tok("cast_", c))
    return " ".join(parts)


class CineMatchEngine:
    # ------------------------------------------------------------------ build
    @classmethod
    def build(cls, movies: pd.DataFrame, users: pd.DataFrame, ratings: pd.DataFrame,
              tags: dict[int, str] | None = None, tmdb: dict[int, dict] | None = None,
              weights: dict | None = None, mf_iterations: int = 15,
              prior_quality: dict[int, tuple[float, float]] | None = None) -> "CineMatchEngine":
        """movies: movie_id,title,year,genres  users: user_id,gender,age,occupation
        ratings: user_id,movie_id,rating
        prior_quality: {movie_id: (score on 1-5, n votes)} from outside (TMDB) for unrated movies"""
        self = cls()
        tags, tmdb = tags or {}, tmdb or {}
        movies = movies.sort_values("movie_id").reset_index(drop=True)
        self.movie_ids = movies["movie_id"].to_numpy(np.int64)
        self.id2idx = {int(m): i for i, m in enumerate(self.movie_ids)}
        self.titles = movies["title"].tolist()
        self.years = movies["year"].astype("float").to_numpy()
        self.genre_str = movies["genres"].tolist()
        self.G = genre_matrix(self.genre_str)
        self.runtime = np.array([(tmdb.get(int(m)) or {}).get("runtime") or np.nan for m in self.movie_ids],
                                dtype=np.float64)
        self.is_new = np.zeros(len(self.movie_ids), dtype=bool)
        self.explore = np.zeros(len(self.movie_ids), dtype=bool)
        n_items = len(self.movie_ids)

        uid = users["user_id"].to_numpy()
        self.user_id2idx = {int(u): i for i, u in enumerate(uid)}
        n_users = len(uid)
        r = ratings[ratings["movie_id"].isin(self.id2idx.keys())].copy()
        r["user_idx"] = r["user_id"].map(self.user_id2idx)
        r["item_idx"] = r["movie_id"].map(self.id2idx)
        r = r.dropna(subset=["user_idx"]).astype({"user_idx": int, "item_idx": int})
        ui, ii, rr = r["user_idx"].to_numpy(), r["item_idx"].to_numpy(), r["rating"].to_numpy(np.float32)

        self.counts = np.bincount(ii, minlength=n_items).astype(np.float32)
        sums = np.bincount(ii, weights=rr, minlength=n_items)
        self.global_mean = float(rr.mean())
        self.means = np.where(self.counts > 0, sums / np.maximum(self.counts, 1), np.nan)
        self.quality = ((sums + BAYES_M * self.global_mean) / (self.counts + BAYES_M)).astype(np.float32)
        for mid, (score, votes) in (prior_quality or {}).items():
            i = self.id2idx.get(int(mid))
            if i is not None and self.counts[i] == 0:
                v = min(float(votes), 50.0)  # an outside score counts like at most 50 ratings
                self.quality[i] = (score * v + BAYES_M * self.global_mean) / (v + BAYES_M)

        log.info("Fitting demographic model...")
        u = users.assign(user_idx=users["user_id"].map(self.user_id2idx))
        self.demo = DemographicModel().fit(r[["user_idx", "item_idx", "rating"]], u, n_items)
        log.info("Fitting knowledge-based model...")
        self.know = KnowledgeModel().fit(self.G, self.years, self.runtime, self.quality, self.counts)
        log.info("Fitting content-based model (TF-IDF)...")
        docs = [movie_doc(t, y, g, tags.get(int(m), ""), tmdb.get(int(m)))
                for m, t, y, g in zip(self.movie_ids, self.titles, self.years, self.genre_str)]
        self.content = ContentModel().fit(docs)
        log.info("Fitting item-kNN collaborative filtering...")
        self.cf = ItemKNN().fit(ui, ii, rr, n_users, n_items)
        log.info("Fitting matrix factorisation: explicit biased ALS (rating prediction)...")
        self.mf = ALSMF(iterations=mf_iterations).fit(ui, ii, rr, n_users, n_items)
        log.info("Fitting matrix factorisation: implicit ALS / WRMF (top-N ranking)...")
        self.mf_rank = ImplicitALS(factors=64, reg=30.0, alpha=1.0, iterations=10).fit(ui, ii, rr, n_users, n_items)
        self.weights = weights or DEFAULT_WEIGHTS
        return self

    def save(self, path: Path) -> None:
        joblib.dump(self, path, compress=3)

    @staticmethod
    def load(path: Path) -> "CineMatchEngine":
        eng = joblib.load(path)
        if not hasattr(eng, "explore"):  # models saved by an older version
            eng.explore = eng.is_new.copy()
        return eng

    def mark_cold(self, movie_ids, explore: bool) -> None:
        """Unrated movies that entered at training time: item cold start (+ exploration boost)."""
        for m in movie_ids:
            i = self.id2idx.get(int(m))
            if i is not None and self.counts[i] == 0:
                self.is_new[i] = True
                self.explore[i] = explore

    # --------------------------------------------------------------- helpers
    @property
    def n_items(self) -> int:
        return len(self.movie_ids)

    def to_idx(self, user_ratings: dict[int, float]) -> tuple[np.ndarray, np.ndarray]:
        pairs = [(self.id2idx[m], r) for m, r in user_ratings.items() if m in self.id2idx]
        if not pairs:
            return np.array([], dtype=np.int64), np.array([], dtype=np.float32)
        idx, rat = zip(*pairs)
        return np.array(idx, dtype=np.int64), np.array(rat, dtype=np.float32)

    def availability(self) -> dict[str, np.ndarray]:
        supported = (self.counts >= MIN_SUPPORT) & ~self.is_new
        everything = np.ones(self.n_items, dtype=bool)
        return {"demographic": supported, "cf": supported, "mf": supported,
                "content": everything, "knowledge": everything}

    def component_scores(self, profile: dict, rated: np.ndarray, ratings: np.ndarray,
                         components=APPROACHES) -> dict[str, np.ndarray]:
        out: dict[str, np.ndarray] = {}
        if "demographic" in components:
            out["demographic"] = self.demo.score(profile.get("gender"), profile.get("age"),
                                                 profile.get("occupation"))
        if "knowledge" in components:
            out["knowledge"] = self.know.profile_score(profile.get("favorite_genres") or [])
        if len(rated):
            if "content" in components:
                out["content"] = self.content.score(rated, ratings)
            if "cf" in components:
                out["cf"] = self.cf.score(rated, ratings)
            if "mf" in components:
                out["mf"] = self.mf_rank.score(rated, ratings)
        return out

    def _candidates(self, exclude: np.ndarray) -> np.ndarray:
        cand = np.ones(self.n_items, dtype=bool)
        if len(exclude):
            cand[exclude] = False
        return cand

    # -------------------------------------------------------------- hybrid
    def recommend(self, profile: dict, user_ratings: dict[int, float], n: int = 20,
                  exclude_ids: list[int] | None = None, max_unrated: int | None = 3) -> dict:
        """max_unrated: at most this many unrated catalogue movies (the TMDB import) in the list, so
        they share the list with rated movies instead of taking it over (None = no limit)."""
        rated, ratings = self.to_idx(user_ratings)
        stage = stage_for(len(rated))
        weights = self.weights[stage]
        scores = self.component_scores(profile, rated, ratings)
        excl = np.concatenate([rated, [self.id2idx[m] for m in (exclude_ids or []) if m in self.id2idx]]).astype(int)
        hybrid, contrib = combine(scores, self.availability(), weights, self._candidates(excl),
                                  cold_items=self.is_new, boost_items=self.explore)
        if max_unrated is None:
            top = self._top(hybrid, n)
        else:
            unrated = self.is_new & ~self.explore
            ranked = self._top(hybrid, n + int(unrated.sum()))
            keep, used = [], 0
            for i in ranked:
                if unrated[i]:
                    if used >= max_unrated:
                        continue
                    used += 1
                keep.append(i)
                if len(keep) == n:
                    break
            top = np.array(keep, dtype=int)
        items = self._explain(top, hybrid, contrib, profile, rated, ratings)
        return {"stage": stage, "stage_info": STAGE_INFO[stage], "weights": weights,
                "n_ratings": int(len(rated)), "items": items}

    def recommend_approach(self, approach: str, profile: dict, user_ratings: dict[int, float],
                           n: int = 20) -> dict:
        """Top-N from one approach alone (used by the Approach Lab page and evaluation)."""
        rated, ratings = self.to_idx(user_ratings)
        scores = self.component_scores(profile, rated, ratings, components=[approach])
        if approach not in scores:
            return {"approach": approach, "items": [], "note": "Needs at least one rating."}
        cand = self._candidates(rated) & self.availability()[approach]
        s = np.where(cand, scores[approach], -np.inf)
        top = self._top(s, n)
        contrib = {approach: np.where(cand, 1.0, 0.0)}
        items = self._explain(top, s, contrib, profile, rated, ratings)
        return {"approach": approach, "label": APPROACH_LABELS[approach], "items": items}

    @staticmethod
    def _top(s: np.ndarray, n: int) -> np.ndarray:
        finite = np.isfinite(s)
        n = min(n, int(finite.sum()))
        if n <= 0:
            return np.array([], dtype=int)
        top = np.argpartition(-np.where(finite, s, -1e9), n - 1)[:n]
        return top[np.argsort(-s[top])]

    # ---------------------------------------------------------- explanations
    def _explain(self, top, hybrid, contrib, profile, rated, ratings) -> list[dict]:
        if not len(top):
            return []
        names = list(contrib.keys())
        C = np.stack([contrib[k][top] for k in names], axis=1) if names else np.zeros((len(top), 0))
        content_best = cf_best = None
        if len(rated):
            if "content" in names:
                content_best = self.content.explain(top, rated, ratings)
            if "cf" in names:
                cf_best = self.cf.explain(top, rated, ratings)
        favs = set(profile.get("favorite_genres") or [])
        out = []
        for row, i in enumerate(top):
            driver = names[int(C[row].argmax())] if names else "knowledge"
            if driver == "mf":  # latent factors are hard to explain: prefer a concrete reason
                best = C[row].max()
                for alt in ("cf", "content"):
                    if alt in names and C[row, names.index(alt)] >= 0.5 * best > 0:
                        driver = alt
                        break
            reason = self._reason(driver, int(i), row, profile, favs, rated, content_best, cf_best)
            if self.explore[i]:
                reason = "New arrival · " + reason
            elif self.is_new[i]:
                reason = "Not rated yet · " + reason
            out.append({"movie_id": int(self.movie_ids[i]), "score": round(float(hybrid[i]), 4),
                        "approach": driver, "reason": reason,
                        "contributions": {k: round(float(contrib[k][i]), 3) for k in names}})
        return out

    def _reason(self, driver, i, row, profile, favs, rated, content_best, cf_best) -> str:
        if driver == "content" and content_best is not None and content_best[1][row] > 0:
            return f"Because you liked {self.titles[rated[content_best[0][row]]]}"
        if driver == "cf" and cf_best is not None and cf_best[1][row] > 0:
            return f"People who liked {self.titles[rated[cf_best[0][row]]]} also liked this"
        if driver == "mf":
            return "Matches your taste profile (matrix factorisation)"
        if driver == "demographic":
            age = AGE_GROUPS.get(int(profile.get("age") or 25), "")
            occ_code = int(profile.get("occupation") or 0)
            who = "men" if profile.get("gender") == "M" else "women"
            occ = f" ({OCCUPATIONS[occ_code].lower()})" if occ_code in OCCUPATIONS and occ_code != 0 else ""
            return f"Popular with {who} aged {age}{occ}"
        movie_genres = set(self.genre_str[i].split("|"))
        hit = [g for g in GENRES if g in movie_genres & favs]
        if hit:
            return "Matches your favourite genres: " + ", ".join(hit[:3])
        return f"Highly rated {self.genre_str[i].split('|')[0]}"

    # ---------------------------------------------------------- other APIs
    def similar(self, movie_id: int, n: int = 12) -> list[dict]:
        """Content neighbours, re-ranked so well-liked look-alikes beat obscure ones."""
        i = self.id2idx[movie_id]
        idx, sims = self.content.similar(i, 60)
        final = 0.75 * sims + 0.25 * (self.quality[idx] - 1) / 4
        order = np.argsort(-final)[:n]
        return [{"movie_id": int(self.movie_ids[idx[j]]), "score": round(float(sims[j]), 3)} for j in order]

    def also_liked(self, movie_id: int, n: int = 12) -> list[dict]:
        i = self.id2idx[movie_id]
        idx, sims = self.cf.neighbours(i, n)
        return [{"movie_id": int(self.movie_ids[j]), "score": round(float(s), 3)} for j, s in zip(idx, sims)]

    def predict_rating(self, user_ratings: dict[int, float], movie_id: int) -> float | None:
        """Explicit-MF star prediction for one movie (None for new movies / no history)."""
        i = self.id2idx.get(movie_id)
        rated, ratings = self.to_idx(user_ratings)
        if i is None or not len(rated) or self.is_new[i] or self.counts[i] < MIN_SUPPORT:
            return None
        p, b = self.mf.fold_in(rated, ratings)
        return float(np.clip(self.mf.predict_all(p, b)[i], 1, 5))

    def wizard(self, c: Constraints, user_ratings: dict[int, float], n: int = 24) -> dict:
        rated, _ = self.to_idx(user_ratings)
        idx, util, relaxed = self.know.recommend(c, n=n, exclude=rated)
        return {"items": [{"movie_id": int(self.movie_ids[i]), "score": round(float(u), 4)}
                          for i, u in zip(idx, util)],
                "relaxed": relaxed}

    def onboarding(self, profile: dict, user_ratings: dict[int, float], n: int = 24) -> list[int]:
        """Well-known movies to rate first: demographic favourites spread over the user's genres."""
        rated, _ = self.to_idx(user_ratings)
        demo = self.demo.score(profile.get("gender"), profile.get("age"), profile.get("occupation"))
        know = self.know.profile_score(profile.get("favorite_genres") or [])
        s = 0.5 * demo + 0.3 * know + 0.2 * (np.log1p(self.counts) / np.log1p(self.counts.max()))
        s[self.counts < 300] = -np.inf  # only movies most people have seen
        if len(rated):
            s[rated] = -np.inf
        order = self._top(s, n * 3)
        # diversify: at most n/4 movies sharing the same first genre
        picked, per_genre = [], {}
        for i in order:
            g = self.genre_str[i].split("|")[0]
            if per_genre.get(g, 0) < max(2, n // 4):
                picked.append(int(self.movie_ids[i]))
                per_genre[g] = per_genre.get(g, 0) + 1
            if len(picked) == n:
                break
        return picked

    def add_movie(self, movie_id: int, title: str, year, genres: str, overview: str = "",
                  director: str = "", cast: str = "", runtime=None) -> None:
        """Add a brand-new catalogue item at runtime (item cold start)."""
        self.movie_ids = np.append(self.movie_ids, np.int64(movie_id))
        self.id2idx[int(movie_id)] = len(self.movie_ids) - 1
        self.titles.append(title)
        self.years = np.append(self.years, float(year) if year else np.nan)
        self.genre_str.append(genres)
        g = genre_matrix([genres])[0]
        self.G = np.vstack([self.G, g[None, :]])
        self.runtime = np.append(self.runtime, float(runtime) if runtime else np.nan)
        self.is_new = np.append(self.is_new, True)
        self.explore = np.append(self.explore, True)
        self.counts = np.append(self.counts, np.float32(0))
        self.means = np.append(self.means, np.nan)
        self.quality = np.append(self.quality, np.float32(self.global_mean))
        self.demo.add_item()
        self.know.add_item(g, year, runtime, self.global_mean)
        self.content.add_item(movie_doc(title, year, genres, "",
                                        {"overview": overview, "director": director, "cast": cast}))
        self.cf.add_item()
        self.mf.add_item()
        self.mf_rank.add_item()
