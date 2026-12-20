from datetime import datetime, timezone

from sqlalchemy import (Boolean, DateTime, Float, ForeignKey, Integer, SmallInteger, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def _now():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    gender: Mapped[str] = mapped_column(String(1))           # M / F (MovieLens coding)
    age: Mapped[int] = mapped_column(SmallInteger)            # MovieLens age-group code
    occupation: Mapped[int] = mapped_column(SmallInteger)     # MovieLens occupation code
    favorite_genres: Mapped[str] = mapped_column(String(300), default="")  # "Action|Sci-Fi"
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Movie(Base):
    __tablename__ = "movies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)  # MovieLens id
    title: Mapped[str] = mapped_column(String(300), index=True)
    year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True, index=True)
    genres: Mapped[str] = mapped_column(String(200))          # "Action|Sci-Fi"
    overview: Mapped[str] = mapped_column(Text, default="")
    poster_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    director: Mapped[str] = mapped_column(String(300), default="")
    cast: Mapped[str] = mapped_column(String(500), default="")
    runtime: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    tags: Mapped[str] = mapped_column(Text, default="")
    certification: Mapped[str] = mapped_column(String(10), default="")   # US rating: G / PG / PG-13 / R
    family_friendly: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    collection: Mapped[str] = mapped_column(String(20), default="", index=True)  # "" | recent | egyptian
    avg_rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    num_ratings: Mapped[int] = mapped_column(Integer, default=0, index=True)
    is_new: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Rating(Base):
    __tablename__ = "ratings"
    __table_args__ = (UniqueConstraint("user_id", "movie_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    movie_id: Mapped[int] = mapped_column(ForeignKey("movies.id", ondelete="CASCADE"), index=True)
    rating: Mapped[int] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
