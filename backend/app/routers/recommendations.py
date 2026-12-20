from fastapi import APIRouter, Depends
from sqlalchemy import not_, select
from sqlalchemy.orm import Session

from recsys.constants import APPROACH_LABELS, APPROACHES
from recsys.hybrid import STAGE_INFO, stage_for
from recsys.models.knowledge import Constraints

from ..db import get_db
from ..engine_service import service
from ..models import Movie, Rating, User
from ..schemas import WizardIn
from ..security import current_user
from ..serializers import hide_incomplete, hydrate, showable

router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])


def _ctx(user: User, db: Session):
    return service.profile(user), service.user_ratings(db, user.id)


@router.get("/home")
def home(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Home page rows. The first row is the hybrid; the others show each approach on its own."""
    profile, ratings = _ctx(user, db)
    rows = []
    def outside(cond):
        """ids of movies that do NOT satisfy cond (or are hidden) -> excluded from that row"""
        bad = not_(cond) | not_(showable()) if hide_incomplete(db) else not_(cond)
        return db.scalars(select(Movie.id).where(bad)).all()

    not_family_ids = outside(Movie.family_friendly)
    has_collection = db.scalar(select(Movie.id).where(Movie.collection != "").limit(1)) is not None
    with service.lock:
        eng = service.engine
        hybrid = eng.recommend(profile, ratings, n=20)
        rows.append({"key": "hybrid", "title": "Top picks for you", "approach": "hybrid",
                     "subtitle": f"Hybrid · {hybrid['stage']} stage", "items": hybrid["items"]})
        family = eng.recommend(profile, ratings, n=20, exclude_ids=not_family_ids)
        rows.append({"key": "family", "title": "Family friendly", "approach": "hybrid",
                     "subtitle": "Hybrid · only films rated G / PG with no sexual content",
                     "items": [{**it, "reason": it.get("reason") or "Family friendly"} for it in family["items"]]})
        if has_collection:
            for key, coll, title, sub in (
                    ("recent", "recent", "New releases for you",
                     "Item cold start · films after 2000, nobody has rated them yet → content + knowledge-based"),
                    ("egyptian", "egyptian", "Egyptian cinema for you",
                     "Item cold start · Egyptian films from TMDB → content + knowledge-based")):
                res = eng.recommend(profile, ratings, n=20, exclude_ids=outside(Movie.collection == coll),
                                    max_unrated=None)
                rows.append({"key": key, "title": title, "approach": "content", "subtitle": sub,
                             "items": res["items"]})
        if ratings:
            # anchor = the user's most recent highly-rated movie
            recent = db.execute(select(Rating.movie_id).where(Rating.user_id == user.id, Rating.rating >= 4)
                                .order_by(Rating.created_at.desc()).limit(1)).scalar()
            if recent and recent in eng.id2idx:
                sim = [s for s in eng.similar(recent, 30) if s["movie_id"] not in ratings][:16]
                title = eng.titles[eng.id2idx[recent]]
                rows.append({"key": "because", "title": f"Because you liked {title}", "approach": "content",
                             "subtitle": "Content-based · similar genres, era, tags & credits",
                             "items": [{**s, "reason": f"Similar to {title}", "approach": "content"} for s in sim]})
            cf = eng.recommend_approach("cf", profile, ratings, n=16)
            rows.append({"key": "cf", "title": "People with your taste also loved", "approach": "cf",
                         "subtitle": APPROACH_LABELS["cf"], "items": cf["items"]})
        demo = eng.recommend_approach("demographic", profile, ratings, n=16)
        rows.append({"key": "demographic", "title": "Popular with people like you", "approach": "demographic",
                     "subtitle": APPROACH_LABELS["demographic"], "items": demo["items"]})
        if profile["favorite_genres"]:
            kb = eng.recommend_approach("knowledge", profile, ratings, n=16)
            rows.append({"key": "knowledge", "title": "From your favourite genres", "approach": "knowledge",
                         "subtitle": "Knowledge-based · " + ", ".join(profile["favorite_genres"]),
                         "items": kb["items"]})
    new_ids = db.scalars(select(Movie.id).where(Movie.is_new).order_by(Movie.created_at.desc()).limit(16)).all()
    if new_ids:
        rows.append({"key": "new", "title": "New arrivals", "approach": "content",
                     "subtitle": "Cold-start items · recommended by content & knowledge until they get ratings",
                     "items": [{"movie_id": i, "reason": "New arrival · no ratings yet", "approach": "content"}
                               for i in new_ids]})
    for r in rows:
        r["items"] = hydrate(db, r["items"], user.id)
    return {"stage": hybrid["stage"], "stage_info": hybrid["stage_info"], "weights": hybrid["weights"],
            "n_ratings": hybrid["n_ratings"], "rows": [r for r in rows if r["items"]]}


@router.get("/lab")
def lab(n: int = 10, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every approach side by side + the hybrid, for the 'Approach Lab' page."""
    profile, ratings = _ctx(user, db)
    with service.lock:
        eng = service.engine
        hybrid = eng.recommend(profile, ratings, n=n)
        per = {a: eng.recommend_approach(a, profile, ratings, n=n) for a in APPROACHES}
    stage = stage_for(len(ratings))
    return {
        "stage": stage, "stage_info": STAGE_INFO[stage], "weights": hybrid["weights"], "n_ratings": len(ratings),
        "hybrid": hydrate(db, hybrid["items"], user.id),
        "approaches": [{"key": a, "label": APPROACH_LABELS[a], "weight": hybrid["weights"].get(a, 0),
                        "note": per[a].get("note"), "items": hydrate(db, per[a]["items"], user.id)}
                       for a in APPROACHES],
    }


@router.post("/wizard")
def wizard(body: WizardIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _, ratings = _ctx(user, db)
    c = Constraints(**body.model_dump())
    with service.lock:
        res = service.engine.wizard(c, ratings, n=24)
    items = [{**it, "approach": "knowledge", "reason": "Fits your requirements"} for it in res["items"]]
    return {"relaxed": res["relaxed"], "items": hydrate(db, items, user.id)}


@router.get("/onboarding")
def onboarding(user: User = Depends(current_user), db: Session = Depends(get_db)):
    profile, ratings = _ctx(user, db)
    with service.lock:
        ids = service.engine.onboarding(profile, ratings, n=24)
    return {"n_ratings": len(ratings), "items": hydrate(db, [{"movie_id": i} for i in ids], user.id)}
