from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Movie, Rating, User
from ..schemas import RatingIn
from ..security import current_user
from ..serializers import movie_out

router = APIRouter(prefix="/api/ratings", tags=["ratings"])


@router.get("")
def my_ratings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Rating, Movie).join(Movie, Movie.id == Rating.movie_id)
                      .where(Rating.user_id == user.id).order_by(Rating.created_at.desc())).all()
    return [{"rated_at": r.created_at, **movie_out(m, r.rating).model_dump()} for r, m in rows]


@router.put("/{movie_id}")
def rate(movie_id: int, body: RatingIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    movie = db.get(Movie, movie_id)
    if movie is None:
        raise HTTPException(404, "Movie not found")
    r = db.scalar(select(Rating).where(Rating.user_id == user.id, Rating.movie_id == movie_id))
    n, avg = movie.num_ratings or 0, movie.avg_rating or 0.0
    if r is None:
        db.add(Rating(user_id=user.id, movie_id=movie_id, rating=body.rating))
        movie.avg_rating = (avg * n + body.rating) / (n + 1)
        movie.num_ratings = n + 1
    else:
        movie.avg_rating = avg + (body.rating - r.rating) / max(n, 1)
        r.rating = body.rating
    db.commit()
    return {"movie_id": movie_id, "rating": body.rating}


@router.delete("/{movie_id}", status_code=204)
def unrate(movie_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.scalar(select(Rating).where(Rating.user_id == user.id, Rating.movie_id == movie_id))
    if r is None:
        return
    movie = db.get(Movie, movie_id)
    n = movie.num_ratings or 0
    movie.avg_rating = ((movie.avg_rating or 0) * n - r.rating) / (n - 1) if n > 1 else None
    movie.num_ratings = max(n - 1, 0)
    db.delete(r)
    db.commit()
