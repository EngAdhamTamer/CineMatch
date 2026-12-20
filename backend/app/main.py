import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, insert, select, update

from .config import settings
from .db import Base, SessionLocal, engine, upgrade_schema
from .engine_service import service
from .models import Movie, Rating, User
from .routers import auth, meta, movies, ratings, recommendations
from .security import hash_password

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("cinematch")


META_FIELDS = ("overview", "poster_url", "director", "cast", "runtime", "tags",
               "certification", "family_friendly", "collection")


def sync_metadata(db) -> None:
    """Copy posters / overviews / cast from a retrained movies.json onto existing rows
    (e.g. after TMDB_API_KEY was added). Ratings stats and app-added movies are left alone."""
    path = settings.artifacts_dir / "movies.json"
    if not path.exists():
        return
    fresh = {m["id"]: m for m in json.loads(path.read_text("utf-8"))}
    # movies the DB does not have yet (e.g. the TMDB post-2000 / Egyptian import)
    have = set(db.scalars(select(Movie.id)))
    missing = [m for mid, m in fresh.items() if mid not in have]
    if missing:
        db.execute(insert(Movie), missing)
        db.commit()
        log.info("Added %d movies from the catalogue", len(missing))
    cols = [Movie.id] + [getattr(Movie, f) for f in META_FIELDS]
    changes = []
    for row in db.execute(select(*cols)):
        new = fresh.get(row[0])
        if not new:
            continue
        diff = {f: new.get(f) for i, f in enumerate(META_FIELDS, 1)
                if new.get(f) not in (None, "") and new.get(f) != row[i]}
        if diff:
            changes.append({"id": row[0], **diff})
    if changes:
        db.execute(update(Movie), changes)
        db.commit()
        log.info("Updated metadata for %d movies", len(changes))


def seed() -> None:
    """First start: load the catalogue into the DB and create the admin / demo accounts."""
    with SessionLocal() as db:
        if not db.scalar(select(func.count()).select_from(Movie)):
            catalogue = json.loads((settings.artifacts_dir / "movies.json").read_text("utf-8"))
            db.execute(insert(Movie), catalogue)
            db.commit()
            log.info("Seeded %d movies", len(catalogue))
        else:
            sync_metadata(db)

        if settings.admin_password and not db.scalar(select(User).where(User.username == settings.admin_username)):
            db.add(User(username=settings.admin_username, password_hash=hash_password(settings.admin_password),
                        gender="M", age=25, occupation=12, favorite_genres="Sci-Fi|Action|Drama", is_admin=True))
            db.commit()
            log.info("Created admin account '%s'", settings.admin_username)

        demo_file = settings.artifacts_dir / "demo_user.json"
        if (settings.demo_password and demo_file.exists()
                and not db.scalar(select(User).where(User.username == settings.demo_username))):
            d = json.loads(demo_file.read_text())
            u = User(username=settings.demo_username, password_hash=hash_password(settings.demo_password),
                     gender=d["gender"], age=d["age"], occupation=d["occupation"],
                     favorite_genres="|".join(d["favorite_genres"]))
            db.add(u)
            db.flush()
            db.add_all([Rating(user_id=u.id, movie_id=m, rating=r) for m, r in d["ratings"]])
            db.commit()
            log.info("Created demo account '%s' with %d ratings", settings.demo_username, len(d["ratings"]))


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    upgrade_schema()
    service.load()
    seed()
    with SessionLocal() as db:
        service.sync_new_movies(db)
    log.info("CineMatch API ready")
    yield


app = FastAPI(title="CineMatch API", version="1.0", lifespan=lifespan,
              docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
for r in (auth.router, movies.router, ratings.router, recommendations.router, meta.router):
    app.include_router(r)
