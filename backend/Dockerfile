# CineMatch backend: FastAPI API + the recommender training job (same image, different command)
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/data/raw \
    ARTIFACTS_DIR=/data/artifacts

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY recsys ./recsys
COPY app ./app

RUN useradd --create-home --uid 1000 cinematch && mkdir -p /data && chown -R cinematch /data
USER cinematch

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/api/health').status==200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
