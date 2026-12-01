FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_TITLE="Student Directory" \
    DB_PATH=/data/students.db \
    PORT=5000

WORKDIR /app

# Non-root user (UID 10001) that owns /data
RUN groupadd --gid 10001 app \
 && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && mkdir -p /data && chown app:app /data

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY app.py .

USER 10001
EXPOSE 5000
VOLUME ["/data"]

# gunicorn keeps worker heartbeat files in /tmp, which is a writable emptyDir in Kubernetes
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--worker-tmp-dir", "/tmp", "app:app"]
