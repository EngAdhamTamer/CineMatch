"""Shared vocabularies for MovieLens 1M (genres, age groups, occupations) and app moods."""

GENRES = [
    "Action", "Adventure", "Animation", "Children's", "Comedy", "Crime",
    "Documentary", "Drama", "Fantasy", "Film-Noir", "Horror", "Musical",
    "Mystery", "Romance", "Sci-Fi", "Thriller", "War", "Western",
]
GENRE_INDEX = {g: i for i, g in enumerate(GENRES)}

# MovieLens 1M age codes -> label
AGE_GROUPS = {
    1: "Under 18",
    18: "18-24",
    25: "25-34",
    35: "35-44",
    45: "45-49",
    50: "50-55",
    56: "56+",
}
AGE_CODES = list(AGE_GROUPS.keys())

# MovieLens 1M occupation codes -> label
OCCUPATIONS = {
    0: "Other / not specified",
    1: "Academic / educator",
    2: "Artist",
    3: "Clerical / admin",
    4: "College / grad student",
    5: "Customer service",
    6: "Doctor / health care",
    7: "Executive / managerial",
    8: "Farmer",
    9: "Homemaker",
    10: "K-12 student",
    11: "Lawyer",
    12: "Programmer",
    13: "Retired",
    14: "Sales / marketing",
    15: "Scientist",
    16: "Self-employed",
    17: "Technician / engineer",
    18: "Tradesman / craftsman",
    19: "Unemployed",
    20: "Writer",
}
OCC_CODES = list(OCCUPATIONS.keys())

GENDERS = {"M": "Male", "F": "Female"}

# Knowledge-based "mood" -> genres it maps to (domain knowledge rules)
MOODS = {
    "feel-good": ["Comedy", "Animation", "Children's", "Musical", "Romance"],
    "thrilling": ["Action", "Thriller", "Adventure", "Crime"],
    "dark": ["Horror", "Film-Noir", "Crime", "Mystery"],
    "thoughtful": ["Drama", "Documentary", "War"],
    "romantic": ["Romance", "Drama", "Musical"],
    "mind-bending": ["Sci-Fi", "Mystery", "Fantasy", "Thriller"],
    "family": ["Children's", "Animation", "Adventure", "Comedy"],
    "epic": ["War", "Western", "Adventure", "Fantasy"],
}

APPROACHES = ["demographic", "knowledge", "content", "cf", "mf"]
APPROACH_LABELS = {
    "demographic": "Demographic",
    "knowledge": "Knowledge-based",
    "content": "Content-based",
    "cf": "Collaborative filtering (item-kNN)",
    "mf": "Matrix factorization (implicit ALS)",
}

# Switching thresholds (number of ratings the user has)
WARM_MIN = 1   # 1..HOT_MIN-1 ratings -> warm stage
HOT_MIN = 20   # >= HOT_MIN ratings -> hot stage (same as the MovieLens minimum)

# Items with fewer ratings than this are not recommended by CF/MF/demographic
# (unless they are new catalogue items, which are handled by content/knowledge).
MIN_SUPPORT = 10
