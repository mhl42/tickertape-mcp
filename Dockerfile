FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install . && useradd --system --no-create-home tickertape-mcp

USER tickertape-mcp
EXPOSE 8000
# Requires TICKERTAPE_AUTH_TOKEN, TELEGRAM_API_ID, TELEGRAM_API_HASH and
# TELEGRAM_SESSION from the host's secret store. Listens on $PORT, default 8000.
CMD ["tickertape-mcp", "serve", "--http", "--host", "0.0.0.0"]
