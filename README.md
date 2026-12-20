# CineMatch: Hybrid Movie Recommender

CineMatch is a containerised web app where users register, browse and rate movies (1–5 stars), and get
personalised recommendations from a **hybrid** of five recommender approaches trained on **MovieLens 1M**.

| | |
|---|---|
| Course | Recommender Systems, team project (8 students) |
| Dataset | MovieLens 1M: 6,040 users, 3,883 movies, 1,000,209 ratings (1–5), user demographics |
| Stack | React (Vite) · FastAPI · PostgreSQL · NumPy / SciPy / scikit-learn · Nginx · Docker Compose |

---

## 1. Where each approach is used

| Approach | Model | Where it appears in the app | Why it fits there |
|---|---|---|---|
| **Demographic** | Per-segment ratings with hierarchical Bayesian shrinkage: global → age → (gender, age) → (gender, age, occupation) | "Popular with people like you" row; leads the **cold-start** hybrid; picks the onboarding movies | Needs only the sign-up form, so it works before the first rating |
| **Knowledge-based** | Constraint filtering + utility ranking with **gradual constraint relaxation** (mood → genres, era, min rating, runtime, mainstream / hidden gem) | **Movie Night Wizard** page; "From your favourite genres" row; cold/warm hybrid | The user states explicit needs ("a feel-good 90s hidden gem"); no history required |
| **Content-based** | TF-IDF over genres, decade, title, MovieLens tags (+ TMDB overview, director, cast, keywords if enabled); user profile = rating-weighted sum of item vectors | "Because you liked X" row; "More like this" on every movie page; **new-item cold start** | Works from the first rating and for brand-new movies nobody has rated |
| **Collaborative filtering** | Item-based kNN, adjusted cosine on user-mean-centred ratings, co-rating shrinkage, top-50 neighbours | "People with your taste also loved" row; "People who liked this also liked" on movie pages; 20% of the hot hybrid | Captures what similar audiences watch beyond genre labels. Works instantly for new users because similarities are item-item |
| **Matrix factorization** | Two ALS models: **explicit biased MF** (μ + b_u + b_i + p_u·q_i, 48 factors) predicts star ratings; **implicit ALS / WRMF** (Hu, Koren & Volinsky, 64 factors) ranks top-N. New users are **folded in** with one least-squares step, so no retraining is needed | Leads "Top picks for you" (60% of the hot hybrid); "★ predicted for you" on every movie page | Best accuracy once a user has history: lowest RMSE of the single models, best NDCG@10 of the single models |

## 2. Hybrid strategy (switching + weighting)

**Switching** by the number of ratings the user has. The weights below were **grid-searched** (step 0.1) to
maximise NDCG@10 on 500 tuning users, then reported on 1,500 *different* test users:

| Stage | User's ratings | Tuned weights |
|---|---|---|
| Cold | 0 | demographic 70% · knowledge-based 30% |
| Warm | 1–19 | demographic 50% · knowledge-based 40% · MF 10% |
| Hot | ≥ 20 | MF 60% · CF 20% · content-based 10% · knowledge-based 10% |

The tuning data shows how a recommender should change as it learns about a user. With 0–5 ratings, "what
people like you watch" beats any personal signal. Once there is history, MF, CF and content take over.

**Weighting:** each component's scores are z-normalised over the candidate movies and blended with the stage
weights. A component that cannot score a movie is left out for that movie and the rest are renormalised, with
a damping factor so that partial evidence does not beat full evidence.

**Cold start**
* *New user*: the demographic and knowledge-based models run on the sign-up form (gender, age group, occupation,
  favourite genres). Onboarding asks the user to rate well-known movies chosen for their segment. CF and MF need
  no retraining: CF works because similarities are item-item, and MF folds the user in from their ratings.
* *New item*: an admin adds a movie on **Add Movie**. Nobody has rated it, so CF, MF and demographic know nothing
  about it, and the hybrid **switches that item** to a content (60%) + knowledge (40%) model. A small
  **exploration boost** makes sure a new movie that matches the user above average is actually shown and can
  collect its first ratings. It also appears in a **New arrivals** row and is live straight away, with no
  retraining. Example: a new Sci-Fi/Action movie ranked #15 for a cold-start Sci-Fi fan and did not appear for
  an animation fan.
* *Imported catalogue (cold-start at scale)*: MovieLens 1M stops in 2000 and has almost no Egyptian films.
  With a TMDB key the trainer imports ~400 well-known films released after 2000 and ~200 Egyptian films
  (`recsys/tmdb_import.py`, only movies with a poster and an overview). They have **no ratings**, so they are
  item cold-start items: content-based (overview, genres, director, cast, keywords) + knowledge-based (genres,
  year, TMDB score as a prior for quality) recommend them. They do not get the exploration boost (that is only
  for movies an admin adds), so they do not flood the main list; Home shows them in their own **New releases**
  and **Egyptian cinema** rows, and Browse can filter by collection. The evaluation uses MovieLens ratings only,
  so these movies do not change the numbers in section 3.

Every recommendation carries an **explanation** taken from the component that contributed most, for example
"Because you liked The Matrix", "People who liked Fargo also liked this" or "Popular with women aged 35-44".
The **Approach Lab** page shows the five approaches side by side with the hybrid, including a per-movie
contribution bar. It is useful for the live demo and for the individual questions.

**Family friendly** (a knowledge-style hard constraint on top of the hybrid): a movie qualifies when its US
rating from TMDB is G, or PG (before 1985 only for children's / animated films, because PG then could still
include nudity), and none of its TMDB keywords mentions sex or nudity. Unrated movies qualify only as
children's films. Home has a *Family friendly* row (the hybrid restricted to these movies) and Browse has a
filter. With TMDB enabled, lists only show movies that have both a poster and an overview.

## 3. Evaluation results (MovieLens 1M)

Protocol (`recsys/evaluate.py`): per-user random 80/20 split (seed 42); models trained on the 80% only;
relevant = held-out rating ≥ 4; candidates = every movie the user has not rated in training. The full output
is in `artifacts/evaluation.json` and on the in-app **Evaluation** page; screenshot that page for the report.

**Rating prediction** (all 200,016 held-out ratings)

| Model | RMSE | MAE |
|---|---|---|
| User mean + item bias (baseline) | 0.9358 | 0.7364 |
| Demographic | 0.9858 | 0.7870 |
| Content-based (content-kNN) | 0.9881 | 0.7857 |
| Collaborative filtering (item-kNN) | 0.9107 | 0.7020 |
| Matrix factorization (explicit ALS) | 0.8656 | 0.6781 |
| **Hybrid (weighted)** | **0.8545** | **0.6717** |

**Top-10 ranking, returning users ("hot": all training ratings)**

| Model | Precision@10 | Recall@10 | NDCG@10 | Coverage |
|---|---|---|---|---|
| Popularity (baseline) | 0.1525 | 0.0858 | 0.1782 | 1.5% |
| Demographic | 0.1438 | 0.0801 | 0.1649 | 3.9% |
| Knowledge-based | 0.0957 | 0.0578 | 0.1187 | 5.3% |
| Content-based | 0.0271 | 0.0275 | 0.0299 | 17.2% |
| Collaborative filtering (item-kNN) | 0.2353 | 0.1474 | 0.2836 | 14.0% |
| Matrix factorization (implicit ALS) | 0.2942 | 0.2195 | 0.3621 | 23.6% |
| Hybrid (hand-set weights) | 0.2908 | 0.2075 | 0.3637 | 17.9% |
| **Hybrid (tuned weights)** | **0.3233** | **0.2264** | **0.3973** | 19.9% |

**Cold start** (NDCG@10): with only 5 ratings ("warm"), the tuned hybrid scores 0.186, against 0.136 for CF and
0.137 for MF on their own. With no ratings ("cold"), demographic + knowledge reaches 0.176, close to the
popularity baseline (0.178) but personalised, with 3.5× its catalogue coverage.

Notes for the report:
* Content-based is weak on its own, but TMDB overviews, directors, cast and keywords (`TMDB_API_KEY`) almost
  doubled its NDCG@10 (0.018 → 0.030). It still earns 10% of the hot hybrid because it adds information the
  other models miss, and it is the only model that can recommend a brand-new movie.
* Explicit MF has the lowest RMSE but ranks poorly, because it predicts *how much* you would like a movie, not
  *whether* you would watch it. That is why the implicit ALS model is used for ranking. The MF hyperparameters
  came from a small preliminary sweep.

## 4. Project structure

```
cinematch/
├── docker-compose.yml        db · trainer (one-shot) · backend · web
├── .env.example
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── recsys/               recommender package (no web code)
│   │   ├── data.py           download + clean MovieLens 1M, tags/links
│   │   ├── tmdb.py           optional posters / overviews / credits
│   │   ├── models/           demographic · knowledge · content · collaborative · mf
│   │   ├── hybrid.py         switching + weighted blending
│   │   ├── engine.py         catalogue + models + explanations + new items
│   │   ├── metrics.py        P@K, R@K, NDCG@K, RMSE, MAE
│   │   ├── evaluate.py       offline protocol + weight tuning
│   │   └── train.py          entry point: python -m recsys.train
│   └── app/                  FastAPI: auth (JWT), movies, ratings, recommendations, evaluation
└── frontend/
    ├── Dockerfile            node build → nginx
    ├── nginx.conf            serves the SPA, proxies /api → backend
    └── src/pages/            Login, Register, Onboarding, Home, Browse, MovieDetail,
                              Wizard, MyRatings, Lab, Evaluation, AddMovie
```

## 5. Deploy on an Ubuntu server (VM)

```bash
# 1. Install Docker Engine + Compose plugin (Ubuntu 22.04 / 24.04)
sudo apt-get update && sudo apt-get install -y ca-certificates curl git
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER && newgrp docker

# 2. Get the code
git clone <your-repo-url> cinematch && cd cinematch

# 3. Configure
cp .env.example .env
nano .env        # set POSTGRES_PASSWORD, JWT_SECRET, ADMIN_PASSWORD, DEMO_PASSWORD (+ TMDB_API_KEY optional)

# 4. Build and start (the first start downloads the data and trains: about 5–10 minutes)
docker compose up -d --build
docker compose logs -f trainer        # watch training / evaluation
docker compose ps                     # db, backend, web = healthy; trainer = exited (0)

# 5. Open the firewall (if ufw is on) and browse to http://<server-ip>/
sudo ufw allow 80/tcp

# 6. Optional, recommended before a live demo: download all TMDB posters once (~200 MB)
#    so the site shows posters even without internet. Re-run to retry any that failed.
docker compose run --rm trainer python -m recsys.posters
docker compose restart backend
```

If the server cannot reach files.grouplens.org, download `ml-1m.zip` and `ml-latest-small.zip` from
https://grouplens.org/datasets/movielens/ yourself, put them in the project folder on the server and run this
before `docker compose up` (a zip that is already there is extracted instead of downloaded):

```bash
docker compose run --rm -v "$PWD:/in" --entrypoint sh trainer -c "mkdir -p /data/raw && cp /in/ml-*.zip /data/raw/"
```

Sign in with the `demo` account to show a returning user (hot stage), with `admin` to add movies, or
register a new account to show cold start.

**Useful commands**

| Task | Command |
|---|---|
| Logs | `docker compose logs -f backend` |
| Retrain including web-app ratings | `docker compose run --rm trainer python -m recsys.train --retrain && docker compose restart backend` |
| Re-run evaluation + retrain | `docker compose run --rm trainer python -m recsys.train --force && docker compose restart backend` |
| Stop | `docker compose down` |
| Full reset (DB + models) | `docker compose down -v` |
| Different port | set `WEB_PORT=8080` in `.env` |

## 6. Run locally without Docker (development)

```bash
# backend (Python 3.12+)
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m recsys.train                                  # data/ + artifacts/
cp ../.env.example ../.env                              # admin / demo passwords are read from it
uvicorn app.main:app --reload --port 8000
# uses SQLite (backend/cinematch.db) when DATABASE_URL is not set

# frontend (Node 20+)
cd frontend && npm install && npm run dev               # http://localhost:5173 (proxies /api to :8000)
```

## 7. API overview

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | account + JWT |
| GET/PUT | `/api/auth/me` | profile (demographics, favourite genres) |
| GET | `/api/movies?q=&genre=&sort=&page=` | browse / search |
| GET | `/api/movies/{id}` | details + content "more like this" + CF "also liked" |
| POST | `/api/movies` | admin: add a new movie (item cold start) |
| GET / PUT / DELETE | `/api/ratings`, `/api/ratings/{movie_id}` | rate 1–5 |
| GET | `/api/recommendations/home` | hybrid + per-approach rows, stage and weights |
| GET | `/api/recommendations/lab` | all approaches side by side |
| POST | `/api/recommendations/wizard` | knowledge-based constraints |
| GET | `/api/recommendations/onboarding` | movies to rate first |
| GET | `/api/evaluation` | offline metrics |

Interactive API docs (Swagger): `http://<server-ip>/api/docs`.
