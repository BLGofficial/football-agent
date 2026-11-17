FROM python:3.12.3-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000

WORKDIR /srv/app

# Dependencies first so the layer survives application-only changes.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY football_agent ./football_agent

# Runtime state (analysis history, API cache, seeded config) lives here and is
# mirrored to durable object storage by football_agent/state_sync.py.
RUN mkdir -p /srv/app/football_agent/data/logos_cache

EXPOSE 8000

CMD ["python", "football_agent/server.py"]
