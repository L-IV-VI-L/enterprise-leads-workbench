FROM python:3.14-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    WORKBENCH_DATA_DIR=/var/lib/workbench

WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir --no-deps -r requirements.txt \
    && python -m pip check \
    && groupadd --gid 10001 workbench \
    && useradd --uid 10001 --gid workbench --no-create-home workbench \
    && install -d -o workbench -g workbench -m 0700 /var/lib/workbench \
    && install -o workbench -g workbench -m 0600 /dev/null /var/lib/workbench/.keep

COPY backend/*.py ./backend/
COPY frontend/*.html frontend/*.css frontend/*.js frontend/juguang-logo.png frontend/login-background-*.webp ./frontend/

USER 10001:10001
EXPOSE 8765

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8765/healthz', timeout=3).close()"]

CMD ["python", "-m", "uvicorn", "backend.server:app", "--host", "0.0.0.0", "--port", "8765", "--no-proxy-headers"]
