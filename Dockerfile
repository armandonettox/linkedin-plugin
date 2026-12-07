# Servidor MCP do LinkedIn em container, com Chromium numa tela virtual (Xvfb).
# O transporte e as portas vem das variaveis LINKEDIN_* (ver README).
FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    LINKEDIN_DATA_DIR=/data \
    LINKEDIN_BROWSER_CHANNEL=chromium \
    DISPLAY=:99

RUN apt-get update \
    && apt-get install -y --no-install-recommends xvfb x11vnc novnc websockify tini libatomic1 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv

WORKDIR /app
COPY server/pyproject.toml server/uv.lock ./server/
RUN cd server && uv sync --frozen --no-dev --extra browser \
    && /app/server/.venv/bin/playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

COPY server ./server
COPY docker/entrypoint.sh docker/login-novnc.sh /usr/local/bin/

RUN useradd --create-home --uid 1000 plugin \
    && mkdir -p /data && chown plugin:plugin /data \
    && chmod +x /usr/local/bin/entrypoint.sh /usr/local/bin/login-novnc.sh
USER plugin

ENV PATH="/app/server/.venv/bin:${PATH}"
WORKDIR /app/server
VOLUME ["/data"]
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/entrypoint.sh"]
