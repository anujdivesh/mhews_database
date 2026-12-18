# MHEWS impact database: Django + gunicorn. Built from the project root:
#   docker build -f deploy/Dockerfile .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first, so code changes don't reinstall them
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Run as a normal user. static/media folders exist (and are owned by it) so the
# Docker volumes mounted there start with the right owner.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/staticfiles /app/media \
    && chown -R app:app /app \
    && chmod +x /app/deploy/entrypoint.sh

USER app
EXPOSE 8000
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
