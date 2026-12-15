FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --all-extras --no-install-project
COPY src ./src
COPY scripts ./scripts
COPY results ./results
COPY data/covenants ./data/covenants
COPY alembic.ini ./
COPY migrations ./migrations
RUN uv sync --frozen --no-dev --all-extras

ENV COVENANTDESK_STATE=/state
VOLUME /state
EXPOSE 8000
CMD ["uv", "run", "--no-sync", "uvicorn", "covenantdesk.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
