FROM node:24-bookworm-slim AS web
WORKDIR /src/web
COPY web/package*.json ./
RUN npm ci --no-fund --no-audit
COPY web/ ./
RUN npx --no-install vue-tsc --noEmit && npx --no-install vite build

FROM python:3.13-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /usr/local/bin/uv
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 BP_DATA=/data PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache
COPY buptpower/ ./buptpower/
COPY --from=web /src/web/dist/ ./web/dist/
COPY collector/ ./collector/
COPY tools/pack_collector.py ./tools/pack_collector.py
COPY LICENSE THIRD_PARTY_NOTICES.txt ./
RUN python tools/pack_collector.py \
    && groupadd --gid 11001 power && useradd -M -u 11001 -g 11001 power \
    && chmod -R a+rX /app/buptpower /app/web/dist \
    && install -d -m 700 -o power -g power /data
USER power
EXPOSE 8765
ENTRYPOINT ["python","-m","buptpower"]
CMD ["serve","--host","0.0.0.0"]
