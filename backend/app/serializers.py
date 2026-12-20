"""Turn DB rows / engine output into API payloads."""
from __future__ import annotations

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from recsys.posters import POSTERS_DIR, local_path

from .models import Movie, Rating, User
from .schemas import MovieOut, RecItem, UserOut


_complete_cache: dict[str, bool] = {}


def showable():
    """SQL condition for movies we show in lists: they need a poster AND an overview.
    Movies an admin added by hand are always shown. If the catalogue has no posters at all
    (no TMDB key), nothing is hidden."""
    return or_(Movie.is_new, and_(Movie.poster_url.is_not(None), Movie.poster_url != "", Movie.overview != ""))


def hide_incomplete(db: Session) -> bool:
    if "on" not in _complete_cache:
        _complete_cache["on"] = bool(db.scalar(select(func.count()).select_from(Movie)
                                               .where(Movie.poster_url.is_not(None))))
    return _complete_cache["on"]


def poster_src(url: str | None) -> str | None:
    """Serve a downloaded copy of a TMDB poster (see recsys/posters.py) so lists still have
    pictures without internet. Posters that were not downloaded keep their TMDB URL."""
    path = local_path(url) if url else None
    if path is not None and path.is_file():
        return "/posters/" + path.relative_to(POSTERS_DIR).as_posix()
    return url


def movie_out(m: Movie, user_rating: int | None = None, with_tags: bool = False) -> MovieOut:
    return MovieOut(id=m.id, title=m.title, year=m.year, genres=[g for g in m.genres.split("|") if g],
                    overview=m.overview or "", poster_url=poster_src(m.poster_url), director=m.director or "",
                    cast=m.cast or "", runtime=m.runtime,
                    tags=(m.tags or "").split()[:15] if with_tags else [],
                    avg_rating=round(m.avg_rating, 2) if m.avg_rating is not None else None,
                    num_ratings=m.num_ratings, is_new=m.is_new, certification=m.certification or "",
                    family_friendly=bool(m.family_friendly), collection=m.collection or "",
                    user_rating=user_rating)


def user_out(u: User, n_ratings: int = 0) -> UserOut:
    return UserOut(id=u.id, username=u.username, gender=u.gender, age=u.age, occupation=u.occupation,
                   favorite_genres=[g for g in (u.favorite_genres or "").split("|") if g],
                   is_admin=u.is_admin, n_ratings=n_ratings)


def hydrate(db: Session, items: list[dict], user_id: int | None = None) -> list[RecItem]:
    """Engine items ({movie_id, score, reason...}) -> RecItem list, order preserved."""
    ids = [it["movie_id"] for it in items]
    if not ids:
        return []
    stmt = select(Movie).where(Movie.id.in_(ids))
    if hide_incomplete(db):
        stmt = stmt.where(showable())
    movies = {m.id: m for m in db.scalars(stmt)}
    mine = {}
    if user_id is not None:
        mine = dict(db.execute(select(Rating.movie_id, Rating.rating)
                               .where(Rating.user_id == user_id, Rating.movie_id.in_(ids))).all())
    out = []
    for it in items:
        m = movies.get(it["movie_id"])
        if m is None:
            continue
        base = movie_out(m, mine.get(m.id)).model_dump()
        out.append(RecItem(**base, score=it.get("score"), reason=it.get("reason"),
                           approach=it.get("approach"), contributions=it.get("contributions")))
    return out
