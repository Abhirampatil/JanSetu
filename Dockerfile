FROM node:24-bookworm-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DB_PATH=/data/jansetu.db PORT=8080
WORKDIR /app
COPY backend/requirements.txt backend/
RUN pip install --no-cache-dir -r backend/requirements.txt && useradd -u 10001 --create-home jansetu && mkdir -p /data && chown jansetu /data && chmod 700 /data
COPY backend/ backend/
COPY --from=web /web/dist frontend/dist
USER jansetu
EXPOSE 8080
HEALTHCHECK --interval=20s --timeout=5s --start-period=10s CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ['PORT']+'/api/health',timeout=3)"
CMD ["sh", "-c", "umask 077 && exec python -m uvicorn backend.main:app --no-access-log --no-proxy-headers --workers 1 --host 0.0.0.0 --port ${PORT}"]
