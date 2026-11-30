FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN npm install --global pnpm@10.11.0 && pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

FROM python:3.14-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 COOKIE_SECURE=true AWS_MEDIA_CONCURRENCY=1
WORKDIR /app
COPY backend/requirements*.txt ./backend/
RUN pip install --no-cache-dir -r backend/requirements.txt && useradd --uid 10001 --create-home appuser
COPY --chown=appuser:appuser backend/ ./backend/
COPY --chown=appuser:appuser deploy/ ./deploy/
COPY --from=frontend --chown=appuser:appuser /build/dist ./frontend/dist/
USER appuser
EXPOSE 10000
CMD ["python", "-m", "deploy.run"]
