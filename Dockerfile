# Reproducible build: pinned base tag + exact pinned dependencies (no resolver, --no-deps).
FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-deps -r requirements.txt

COPY src ./src
COPY tests ./tests
COPY data ./data
COPY benchmarks ./benchmarks

# Default: price the sample evaluation portfolio and write the results to the mounted ./out.
CMD ["python", "-m", "yubi_bond", "price", "--input", "data/sample_trades.csv", "--output", "out/sample_results.csv"]
