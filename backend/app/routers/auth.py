from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Rating, User
from ..schemas import LoginIn, ProfileIn, RegisterIn, TokenOut, UserOut
from ..security import create_token, current_user, hash_password, verify_password
from ..serializers import user_out

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _count(db: Session, user_id: int) -> int:
    return db.scalar(select(func.count()).select_from(Rating).where(Rating.user_id == user_id)) or 0


@router.post("/register", response_model=TokenOut, status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(func.lower(User.username) == body.username.lower())):
        raise HTTPException(409, "Username already taken")
    user = User(username=body.username, password_hash=hash_password(body.password), gender=body.gender,
                age=body.age, occupation=body.occupation, favorite_genres="|".join(body.favorite_genres))
    db.add(user)
    db.commit()
    return TokenOut(token=create_token(user.id), user=user_out(user, 0))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(func.lower(User.username) == body.username.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong username or password")
    return TokenOut(token=create_token(user.id), user=user_out(user, _count(db, user.id)))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return user_out(user, _count(db, user.id))


@router.put("/me", response_model=UserOut)
def update_me(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.gender, user.age, user.occupation = body.gender, body.age, body.occupation
    user.favorite_genres = "|".join(body.favorite_genres)
    db.commit()
    return user_out(user, _count(db, user.id))
