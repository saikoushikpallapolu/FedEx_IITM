FROM node:24-bookworm-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci --ignore-scripts --no-audit
COPY frontend/ .
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY requirements.lock requirements-postgres.txt ./
RUN pip install --no-cache-dir -r requirements.lock -r requirements-postgres.txt
COPY backend backend
COPY frontend/package-lock.json frontend/
COPY --from=ui /ui/dist frontend/dist
RUN useradd --create-home relay && mkdir /app/.relay && chown relay /app/.relay
USER relay
ENV PYTHONDONTWRITEBYTECODE=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
CMD ["python","-m","uvicorn","backend.app.workflow.server:app","--host","0.0.0.0","--port","8080"]
