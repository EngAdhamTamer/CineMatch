from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from recsys.tmdb_import import ID_OFFSET

from ..db import get_db
from ..engine_service import service
from ..models import Movie, Rating, User
from ..schemas import MovieCreate, MovieOut
from ..security import admin_user, current_user
from ..serializers import hide_incomplete, hydrate, movie_out, showable

router = APIRouter(prefix="/api/movies", tags=["movies"])

SORTS = {
    "popular": [Movie.num_ratings.desc()],
    "rating": [Movie.avg_rating.desc().nulls_last(), Movie.num_ratings.desc()],
    "newest": [Movie.year.desc().nulls_last(), Movie.num_ratings.desc()],
    "oldest": [Movie.year.asc().nulls_last(), Movie.num_ratings.desc()],
    "title": [Movie.title.asc()],
}


@router.get("")
def list_movies(q: str = "", genre: str = "", sort: str = Query("popular", pattern="^(popular|rating|newest|oldest|title)$"),
                year_from: int | None = None, year_to: int | None = None, family: bool = False,
                collection: str = Query("", pattern="^(|recent|egyptian|movielens)$"),
                page: int = Query(1, ge=1), page_size: int = Query(24, ge=1, le=100),
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(Movie)
    if hide_incomplete(db):
        stmt = stmt.where(showable())
    if family:
        stmt = stmt.where(Movie.family_friendly)
    if collection:
        stmt = stmt.where(Movie.collection == ("" if collection == "movielens" else collection))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Movie.title.ilike(like), Movie.director.ilike(like), Movie.cast.ilike(like)))
    if genre:
        stmt = stmt.where(Movie.genres.like(f"%{genre}%"))
    if year_from:
        stmt = stmt.where(Movie.year >= year_from)
    if year_to:
        stmt = stmt.where(Movie.year <= year_to)
    if sort == "rating" and collection in ("recent", "egyptian"):
        # Imported TMDB films have no CineMatch ratings yet, so "50+ ratings" would leave this list
        # empty. Rank them by the knowledge model's quality score instead: their TMDB score,
        # Bayesian-shrunk towards the global mean (and real ratings once people rate them).
        candidates = db.scalars(stmt).all()
        with service.lock:
            eng = service.engine
            quality = {m.id: float(eng.quality[eng.id2idx[m.id]]) for m in candidates if m.id in eng.id2idx}
        candidates.sort(key=lambda m: (-quality.get(m.id, 0.0), m.id))
        total = len(candidates)
        rows = candidates[(page - 1) * page_size: page * page_size]
    else:
        if sort == "rating":
            stmt = stmt.where(Movie.num_ratings >= 50)
        total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = db.scalars(stmt.order_by(*SORTS[sort], Movie.id).offset((page - 1) * page_size).limit(page_size)).all()
    mine = dict(db.execute(select(Rating.movie_id, Rating.rating).where(
        Rating.user_id == user.id, Rating.movie_id.in_([m.id for m in rows]))).all())
    return {"items": [movie_out(m, mine.get(m.id)) for m in rows], "total": total, "page": page,
            "pages": max(1, -(-total // page_size))}


@router.get("/{movie_id}")
def movie_detail(movie_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = db.get(Movie, movie_id)
    if m is None:
        raise HTTPException(404, "Movie not found")
    mine = db.scalar(select(Rating.rating).where(Rating.user_id == user.id, Rating.movie_id == movie_id))
    user_ratings = service.user_ratings(db, user.id)
    with service.lock:
        eng = service.engine
        similar = eng.similar(movie_id, 12) if movie_id in eng.id2idx else []
        also = eng.also_liked(movie_id, 12) if movie_id in eng.id2idx else []
        predicted = None if mine else eng.predict_rating(user_ratings, movie_id)
    return {"movie": movie_out(m, mine, with_tags=True),
            "predicted_rating": round(predicted, 2) if predicted else None,  # explicit MF
            "similar": hydrate(db, similar, user.id),        # content-based
            "also_liked": hydrate(db, also, user.id)}        # item-kNN collaborative filtering


@router.post("", response_model=MovieOut, status_code=201)
def add_movie(body: MovieCreate, _: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Add a brand-new movie (no ratings yet) -> demonstrates item cold start."""
    # admin ids: 100000 .. ID_OFFSET-1 (imported TMDB movies use ID_OFFSET + tmdb id)
    new_id = max(100000, (db.scalar(select(func.max(Movie.id)).where(Movie.id < ID_OFFSET)) or 0) + 1)
    m = Movie(id=new_id, title=body.title.strip(), year=body.year, genres="|".join(body.genres),
              overview=body.overview, director=body.director, cast=body.cast, runtime=body.runtime,
              poster_url=body.poster_url or None, num_ratings=0, avg_rating=None, is_new=True)
    db.add(m)
    db.commit()
    with service.lock:
        service.engine.add_movie(m.id, m.title, m.year, m.genres, m.overview, m.director, m.cast, m.runtime)
    return movie_out(m)
