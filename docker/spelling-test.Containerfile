# Test environment for the spelling check (tests/test_spelling.py).
# The repository is mounted at run time (see docker/test-spelling.sh), so the image only
# needs a rebuild when tests/requirements.txt changes.
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
WORKDIR /repo
COPY tests/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
