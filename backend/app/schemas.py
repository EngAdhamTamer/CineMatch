from pydantic import BaseModel, Field, field_validator

from recsys.constants import AGE_GROUPS, GENRES, MOODS, OCCUPATIONS


def _check_genres(v: list[str]) -> list[str]:
    bad = [g for g in v if g not in GENRES]
    if bad:
        raise ValueError(f"Unknown genres: {bad}")
    return v


class ProfileIn(BaseModel):
    gender: str = Field(pattern="^[MF]$")
    age: int
    occupation: int
    favorite_genres: list[str] = []

    @field_validator("age")
    @classmethod
    def _age(cls, v):
        if v not in AGE_GROUPS:
            raise ValueError("Invalid age group")
        return v

    @field_validator("occupation")
    @classmethod
    def _occ(cls, v):
        if v not in OCCUPATIONS:
            raise ValueError("Invalid occupation")
        return v

    @field_validator("favorite_genres")
    @classmethod
    def _favs(cls, v):
        return _check_genres(v)


class RegisterIn(ProfileIn):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=6, max_length=72)


class LoginIn(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    gender: str
    age: int
    occupation: int
    favorite_genres: list[str]
    is_admin: bool
    n_ratings: int = 0


class TokenOut(BaseModel):
    token: str
    user: UserOut


class RatingIn(BaseModel):
    rating: int = Field(ge=1, le=5)


class MovieOut(BaseModel):
    id: int
    title: str
    year: int | None
    genres: list[str]
    overview: str = ""
    poster_url: str | None = None
    director: str = ""
    cast: str = ""
    runtime: int | None = None
    tags: list[str] = []
    avg_rating: float | None = None
    num_ratings: int = 0
    is_new: bool = False
    certification: str = ""
    family_friendly: bool = False
    collection: str = ""
    user_rating: int | None = None


class RecItem(MovieOut):
    score: float | None = None
    reason: str | None = None
    approach: str | None = None
    contributions: dict[str, float] | None = None


class MovieCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    year: int | None = Field(default=None, ge=1890, le=2100)
    genres: list[str] = Field(min_length=1)
    overview: str = ""
    director: str = ""
    cast: str = ""
    runtime: int | None = Field(default=None, ge=1, le=600)
    poster_url: str | None = None

    @field_validator("genres")
    @classmethod
    def _genres(cls, v):
        return _check_genres(v)


class WizardIn(BaseModel):
    genres: list[str] = []
    mood: str | None = None
    exclude_genres: list[str] = []
    year_from: int | None = None
    year_to: int | None = None
    min_rating: float | None = Field(default=None, ge=1, le=5)
    max_runtime: int | None = None
    popularity: str = Field(default="any", pattern="^(any|mainstream|hidden-gem)$")

    @field_validator("mood")
    @classmethod
    def _mood(cls, v):
        if v and v not in MOODS:
            raise ValueError("Unknown mood")
        return v or None

    @field_validator("genres", "exclude_genres")
    @classmethod
    def _genres(cls, v):
        return _check_genres(v)
