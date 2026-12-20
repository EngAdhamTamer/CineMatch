"""Knowledge-based (constraint-based) recommender.

The user states requirements (genres, mood, era, minimum quality, runtime,
mainstream vs hidden gem). Hard constraints filter the catalogue, a utility
function ranks what is left, and when too few movies survive the constraints
are relaxed one by one (least important first) and the user is told which.
Needs no rating history at all, so it also serves cold-start users through the
favourite genres they pick at sign-up.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..constants import GENRE_INDEX, MOODS

MAINSTREAM_MIN = 300
GEM_MIN, GEM_MAX = 20, 300

RELAX_ORDER = ["max_runtime", "min_rating", "popularity", "years", "exclude_genres", "genres"]
MAX_WIDEN = 10  # years added on each side before the era constraint is dropped
RELAX_LABEL = {
    "max_runtime": "maximum runtime",
    "years": "release years",
    "min_rating": "minimum rating",
    "popularity": "mainstream / hidden-gem preference",
    "exclude_genres": "excluded genres",
    "genres": "genre / mood must-match",
}


@dataclass
class Constraints:
    genres: list[str] = field(default_factory=list)
    mood: str | None = None
    exclude_genres: list[str] = field(default_factory=list)
    year_from: int | None = None
    year_to: int | None = None
    min_rating: float | None = None       # on the 1-5 scale (Bayesian average)
    max_runtime: int | None = None        # minutes (only when TMDB data exists)
    popularity: str = "any"               # any | mainstream | hidden-gem

    def wanted(self) -> list[str]:
        out = list(self.genres)
        if self.mood in MOODS:
            out += [g for g in MOODS[self.mood] if g not in out]
        return out


def _gvec(names: list[str], n: int) -> np.ndarray:
    v = np.zeros(n, dtype=np.float32)
    for g in names:
        if g in GENRE_INDEX:
            v[GENRE_INDEX[g]] = 1.0
    return v


class KnowledgeModel:
    def fit(self, genres: np.ndarray, years: np.ndarray, runtime: np.ndarray,
            quality: np.ndarray, counts: np.ndarray) -> "KnowledgeModel":
        self.G = genres.astype(np.float32)
        self.years = years.astype(np.float32)          # NaN when unknown
        self.runtime = runtime.astype(np.float32)      # NaN when unknown
        self.quality = quality.astype(np.float32)      # Bayesian average rating 1..5
        self.counts = counts.astype(np.float32)
        lp = np.log1p(self.counts)
        self.pop = lp / max(lp.max(), 1e-9)
        return self

    def add_item(self, genre_row, year, runtime, quality) -> None:
        self.G = np.vstack([self.G, genre_row[None, :].astype(np.float32)])
        self.years = np.append(self.years, np.float32(year if year else np.nan))
        self.runtime = np.append(self.runtime, np.float32(runtime if runtime else np.nan))
        self.quality = np.append(self.quality, np.float32(quality))
        self.counts = np.append(self.counts, np.float32(0))
        self.pop = np.append(self.pop, np.float32(0))

    # ---- utility ---------------------------------------------------------------
    def _genre_match(self, wanted: list[str]) -> np.ndarray:
        if not wanted:
            return np.ones(len(self.G), dtype=np.float32)
        w = _gvec(wanted, self.G.shape[1])
        # share of the movie's genres that the user asked for, blended with coverage
        hits = self.G @ w
        n_movie = np.maximum(self.G.sum(1), 1)
        return 0.5 * np.minimum(hits, 1) + 0.5 * hits / n_movie

    def utility(self, c: Constraints) -> np.ndarray:
        gm = self._genre_match(c.wanted())
        q = (self.quality - 1) / 4
        if c.popularity == "hidden-gem":  # quality first, a little bonus for being less known
            return 0.45 * gm + 0.50 * q + 0.05 * (1 - self.pop)
        return 0.45 * gm + 0.35 * q + 0.20 * self.pop

    def profile_score(self, favorite_genres: list[str]) -> np.ndarray:
        """Soft score used inside the hybrid: favourite genres + quality + popularity."""
        return self.utility(Constraints(genres=favorite_genres))

    # ---- constraint filtering with relaxation ----------------------------------
    def _mask(self, c: Constraints, active: set[str]) -> np.ndarray:
        m = np.ones(len(self.G), dtype=bool)
        if "genres" in active and c.wanted():
            m &= (self.G @ _gvec(c.wanted(), self.G.shape[1])) > 0
        if "exclude_genres" in active and c.exclude_genres:
            m &= (self.G @ _gvec(c.exclude_genres, self.G.shape[1])) == 0
        if "years" in active:
            if c.year_from:
                m &= np.nan_to_num(self.years, nan=-1) >= c.year_from
            if c.year_to:
                m &= np.nan_to_num(self.years, nan=1e9) <= c.year_to
        if "min_rating" in active and c.min_rating:
            m &= self.quality >= c.min_rating
        if "max_runtime" in active and c.max_runtime:
            m &= np.nan_to_num(self.runtime, nan=0) <= c.max_runtime  # unknown runtime passes
        if "popularity" in active:
            if c.popularity == "mainstream":
                m &= self.counts >= MAINSTREAM_MIN
            elif c.popularity == "hidden-gem":
                m &= (self.counts >= GEM_MIN) & (self.counts < GEM_MAX)
        return m

    def recommend(self, c: Constraints, n: int = 20, exclude: np.ndarray | None = None,
                  min_results: int = 10) -> tuple[np.ndarray, np.ndarray, list[str]]:
        """Returns (item indices, utilities, relaxed constraint labels)."""
        util = self.utility(c)
        c = Constraints(**vars(c))  # copy: relaxation edits it
        active = set(RELAX_ORDER)
        relaxed: list[str] = []
        base = np.ones(len(self.G), dtype=bool)
        if exclude is not None and len(exclude):
            base[exclude] = False
        while True:
            mask = self._mask(c, active) & base
            if mask.sum() >= min_results or not active:
                break
            nxt = next((k for k in RELAX_ORDER if k in active and self._is_set(c, k)), None)
            if nxt is None:
                break
            # gradual relaxation first: lower the rating floor / widen the era a little
            if nxt == "min_rating" and c.min_rating - 0.2 >= 3.0:
                c.min_rating = round(c.min_rating - 0.2, 1)
                note = f"minimum rating lowered to {c.min_rating}"
            elif nxt == "years" and self._widen_years(c):
                note = f"release years widened to {c.year_from or '...'}-{c.year_to or '...'}"
            else:
                active.discard(nxt)
                note = RELAX_LABEL[nxt] + " dropped"
            relaxed = [r for r in relaxed if not r.startswith(note.split(" lowered")[0].split(" widened")[0])]
            relaxed.append(note)
        idx = np.flatnonzero(mask)
        order = idx[np.argsort(-util[idx])][:n]
        return order, util[order], relaxed

    @staticmethod
    def _widen_years(c: Constraints) -> bool:
        """Widen the era by 5 years per side, at most MAX_WIDEN years in total."""
        widened = getattr(c, "_widened", 0)
        if widened >= MAX_WIDEN:
            return False
        if c.year_from:
            c.year_from -= 5
        if c.year_to:
            c.year_to += 5
        c._widened = widened + 5
        return True

    @staticmethod
    def _is_set(c: Constraints, key: str) -> bool:
        return {
            "max_runtime": bool(c.max_runtime),
            "years": bool(c.year_from or c.year_to),
            "min_rating": bool(c.min_rating),
            "popularity": c.popularity in ("mainstream", "hidden-gem"),
            "exclude_genres": bool(c.exclude_genres),
            "genres": bool(c.wanted()),
        }[key]
