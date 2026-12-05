# Reproducible build: immutable base image digest + exact pinned dependencies.
FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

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
