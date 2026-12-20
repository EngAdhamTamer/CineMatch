from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from recsys.constants import (AGE_GROUPS, APPROACH_LABELS, GENRES, HOT_MIN, MIN_SUPPORT, MOODS,
                              OCCUPATIONS)

from ..db import get_db
from ..engine_service import service
from ..models import Movie, Rating, User

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/health")
def health():
    return {"status": "ok", "model_loaded": service.engine is not None}


@router.get("/meta")
def meta(db: Session = Depends(get_db)):
    eng = service.engine
    return {
        "genres": GENRES,
        "age_groups": [{"value": k, "label": v} for k, v in AGE_GROUPS.items()],
        "occupations": [{"value": k, "label": v} for k, v in OCCUPATIONS.items()],
        "moods": [{"value": k, "genres": v} for k, v in MOODS.items()],
        "approaches": APPROACH_LABELS,
        "hot_threshold": HOT_MIN,
        "min_support": MIN_SUPPORT,
        "has_runtime": bool(eng is not None and (eng.runtime == eng.runtime).any()),
        "stats": {
            "movies": db.scalar(select(func.count()).select_from(Movie)),
            "app_users": db.scalar(select(func.count()).select_from(User)),
            "app_ratings": db.scalar(select(func.count()).select_from(Rating)),
        },
    }


@router.get("/evaluation")
def evaluation():
    if not service.evaluation:
        raise HTTPException(404, "Evaluation has not been run yet")
    return service.evaluation
