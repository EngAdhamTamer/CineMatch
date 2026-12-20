"""Loads the trained engine once and gives thread-safe access to it."""
from __future__ import annotations

import json
import logging
import threading

from sqlalchemy import select
from sqlalchemy.orm import Session

from recsys.engine import CineMatchEngine

from .config import settings
from .models import Movie, Rating, User

log = logging.getLogger(__name__)


class EngineService:
    def __init__(self):
        self.engine: CineMatchEngine | None = None
        self.lock = threading.RLock()
        self.evaluation: dict | None = None

    def load(self) -> None:
        path = settings.artifacts_dir / "model.joblib"
        log.info("Loading recommender from %s", path)
        self.engine = CineMatchEngine.load(path)
        ev = settings.artifacts_dir / "evaluation.json"
        self.evaluation = json.loads(ev.read_text()) if ev.exists() else None

    def sync_new_movies(self, db: Session) -> None:
        """Movies added through the admin page after training -> add to the engine."""
        new = db.scalars(select(Movie).where(Movie.is_new)).all()
        with self.lock:
            for m in new:
                if m.id not in self.engine.id2idx:
                    self.engine.add_movie(m.id, m.title, m.year, m.genres, m.overview, m.director, m.cast,
                                          m.runtime)

    @staticmethod
    def profile(user: User) -> dict:
        return {"gender": user.gender, "age": user.age, "occupation": user.occupation,
                "favorite_genres": [g for g in (user.favorite_genres or "").split("|") if g]}

    @staticmethod
    def user_ratings(db: Session, user_id: int) -> dict[int, float]:
        rows = db.execute(select(Rating.movie_id, Rating.rating).where(Rating.user_id == user_id)).all()
        return {int(m): float(r) for m, r in rows}


service = EngineService()
