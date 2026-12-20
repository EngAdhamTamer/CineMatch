"""Hybrid strategy: switching by user stage + weighted blending of component scores.

Stage (switching):
    cold  : 0 ratings            -> demographic + knowledge only
    warm  : 1 .. HOT_MIN-1       -> all five, content/CF weighted up
    hot   : >= HOT_MIN ratings   -> all five, MF/CF weighted up

Weighting: every component's scores are z-normalised over the candidate set and
blended with the stage weights. A component that has no opinion about an item
(e.g. CF/MF for a brand-new movie with no ratings) is left out for that item and
the remaining weights are renormalised.

Item cold start (switching per item): a movie added after training (no ratings,
so CF/MF/demographic know nothing about it), or any item none of the stage's
weighted components can score, switches to ITEM_COLD_WEIGHTS (content + knowledge)
and competes at ITEM_COLD_FACTOR strength; brand-new movies that match the user above
average also get NEW_ITEM_BOOST (exploration). New movies therefore reach users whose
taste profile or favourite genres match them, whatever the user's stage.
"""
from __future__ import annotations

import numpy as np

from .constants import APPROACHES, HOT_MIN, WARM_MIN

DEFAULT_WEIGHTS = {
    "cold": {"demographic": 0.6, "knowledge": 0.4, "content": 0.0, "cf": 0.0, "mf": 0.0},
    "warm": {"demographic": 0.2, "knowledge": 0.1, "content": 0.35, "cf": 0.25, "mf": 0.1},
    "hot": {"demographic": 0.1, "knowledge": 0.05, "content": 0.15, "cf": 0.3, "mf": 0.4},
}

STAGE_INFO = {
    "cold": "No ratings yet: recommendations come from your demographic group and the genres you picked "
            "at sign-up (demographic + knowledge-based).",
    "warm": "A few ratings: they start to personalise the list (fold-in of your ratings), blended with your "
            "demographic group and favourite genres. Weights were tuned offline on held-out users.",
    "hot": "Enough ratings for the full hybrid: matrix factorisation leads, supported by collaborative "
           "filtering and content-based similarity. Weights were tuned offline on held-out users.",
}


ITEM_COLD_WEIGHTS = {"content": 0.6, "knowledge": 0.4}
ITEM_COLD_FACTOR = 0.85
# exploration: a brand-new movie that matches the user above average gets a boost (in z units)
# so it is actually shown and can collect its first ratings (explore vs exploit)
NEW_ITEM_BOOST = 0.75


def stage_for(n_ratings: int) -> str:
    if n_ratings < WARM_MIN:
        return "cold"
    return "warm" if n_ratings < HOT_MIN else "hot"


def zscore(x: np.ndarray, mask: np.ndarray) -> np.ndarray:
    out = np.zeros_like(x, dtype=np.float32)
    if mask.sum() < 2:
        return out
    v = x[mask]
    sd = v.std()
    out[mask] = (v - v.mean()) / (sd if sd > 1e-9 else 1.0)
    return out


def combine(scores: dict[str, np.ndarray], avail: dict[str, np.ndarray], weights: dict[str, float],
            candidates: np.ndarray, cold_items: np.ndarray | None = None,
            boost_items: np.ndarray | None = None) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Return (hybrid score per item, weighted z contribution per component).

    candidates: boolean mask of items that may be recommended.
    Items that are not candidates get -inf.
    cold_items: unrated items -> scored by content + knowledge only (item cold start).
    boost_items: items that also get the exploration boost (default: cold_items). Movies added by an
    admin are boosted; the hundreds of imported TMDB movies are not, so they do not flood the lists.
    """
    n = len(candidates)
    num = np.zeros(n, dtype=np.float32)
    den = np.zeros(n, dtype=np.float32)
    contrib: dict[str, np.ndarray] = {}
    for name in APPROACHES:
        w = weights.get(name, 0.0)
        if w <= 0 or name not in scores:
            continue
        m = avail[name] & candidates
        z = zscore(scores[name], m)
        c = np.where(m, w * z, 0).astype(np.float32)
        contrib[name] = c
        num += c
        den += np.where(m, w, 0)
    # coverage = share of the stage's weight that could score the item; items scored by
    # only some components are damped so partial evidence does not beat full evidence
    total = sum(weights.get(k, 0.0) for k in APPROACHES if k in scores) or 1.0
    coverage = den / total
    # item cold start: new movies + items no weighted component could score -> content + knowledge
    cold = (den == 0) & candidates
    if cold_items is not None:
        cold |= cold_items & candidates
    factor = 0.5 + 0.5 * coverage
    if cold.any():
        num[cold] = 0
        den[cold] = 0
        for c in contrib.values():
            c[cold] = 0
        for name, w in ITEM_COLD_WEIGHTS.items():
            if name not in scores:
                continue
            z = zscore(scores[name], avail[name] & candidates)
            c = np.where(cold & avail[name], w * z, 0).astype(np.float32)
            contrib[name] = contrib.get(name, np.zeros(n, np.float32)) + c
            num += c
            den += np.where(cold & avail[name], w, 0)
        factor = np.where(cold, ITEM_COLD_FACTOR, factor)
    out = np.where(den > 0, num / np.maximum(den, 1e-9) * factor, -np.inf).astype(np.float32)
    boost = cold_items if boost_items is None else boost_items
    if boost is not None:
        out[boost & (out > 0)] += NEW_ITEM_BOOST
    out[~candidates] = -np.inf
    return out, contrib
