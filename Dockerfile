FROM node:22-bookworm-slim AS web
WORKDIR /code/upstream/navidrome/ui
COPY upstream/navidrome/ui/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY prepare-ui.mjs /code/
COPY scripts/npm-notices.mjs /code/scripts/
COPY upstream/navidrome/ui/ ./
RUN node /code/prepare-ui.mjs && node /code/scripts/npm-notices.mjs && npm run build

FROM python:3.12-slim-bookworm
ARG REVISION=local
LABEL org.opencontainers.image.title="Sunrain Music" \
      org.opencontainers.image.source="https://github.com/billconan2017/sunrain-music" \
      org.opencontainers.image.licenses="GPL-3.0-only" \
      org.opencontainers.image.revision="$REVISION"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FPCALC=/usr/bin/fpcalc
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libchromaprint-tools ca-certificates \
    && fpcalc -version && rm -rf /var/lib/apt/lists/*
COPY requirements.lock .
RUN python -m pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: --no-deps -r requirements.lock && python -m pip check
COPY --from=web /code/upstream/navidrome/ui/build/ ui/
COPY --from=web /notices/ /licenses/npm/
COPY upstream/navidrome/ /source/navidrome/
COPY prepare-ui.mjs Dockerfile requirements.lock /source/
COPY scripts/ /source/scripts/
COPY LICENSE THIRD_PARTY_NOTICES.md /licenses/
COPY service/ ./
RUN TMPDIR=/dev/shm python -B -m unittest discover -v -p 'test_*.py'
USER 1000:1000
EXPOSE 8080
CMD ["python","-B","server.py"]
