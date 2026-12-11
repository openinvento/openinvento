# Test environment for the backend: the same Python version as CI and the production image,
# with the production dependencies from pyproject.toml plus the linters the CI runs.
# The source is mounted at run time (see docker/test-backend.sh), so the image only
# needs a rebuild when the dependencies change.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml /tmp/pyproject.toml
RUN pip install --no-cache-dir /tmp \
    && pip install --no-cache-dir ruff==0.17.6 bandit==1.9.4 coverage==7.18.0
