# Sliphaven runs as an unprivileged user in a slim image with its dependencies
# installed from the lock file, so a container and a laptop resolve the same
# versions.
FROM python:3.12-slim AS build

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
WORKDIR /build
COPY requirements.lock ./
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.lock
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN /opt/venv/bin/pip install --no-deps .

FROM python:3.12-slim

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SLIPHAVEN_DB=/data/sliphaven.db

RUN groupadd --system --gid 1001 sliphaven \
    && useradd --system --uid 1001 --gid sliphaven --create-home sliphaven \
    && mkdir -p /data && chown sliphaven:sliphaven /data

COPY --from=build /opt/venv /opt/venv
USER sliphaven
WORKDIR /home/sliphaven
VOLUME ["/data"]

HEALTHCHECK --interval=60s --timeout=10s --retries=3 \
    CMD ["sliphaven", "healthcheck"]

ENTRYPOINT ["sliphaven"]
CMD ["--help"]
