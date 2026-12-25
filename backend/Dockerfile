# Backend image; the last stage is the default target.
#
#   builder  runtime dependencies from requirements.lock, hashes required
#   listens  the same and what the model needs, from requirements-grid.lock
#   test     runtime + dev dependencies + tests/: built by the probes only
#   grid     what measures the beat (app/grid): its own dependencies and the model
#   runtime  what runs on a box: no tests, no dev tools, no documents
#
# PRIMER_RELEASE and PRIMER_COMMIT are build arguments the machine passes to
# every build (contract 3 rule 19); /health and every log line carry them.
# A build without either stops at the first RUN of `base` with its name.

FROM python:3.12-slim@sha256:a0f57064cbdcd6285fa45f51237ab0b35ea8ebaed06a1f5973e89e19dfb86704 AS builder
WORKDIR /build
COPY requirements.lock ./
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --require-hashes -r requirements.lock

FROM python:3.12-slim@sha256:a0f57064cbdcd6285fa45f51237ab0b35ea8ebaed06a1f5973e89e19dfb86704 AS listens
WORKDIR /build
COPY requirements-grid.lock ./
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --require-hashes -r requirements-grid.lock

FROM python:3.12-slim@sha256:a0f57064cbdcd6285fa45f51237ab0b35ea8ebaed06a1f5973e89e19dfb86704 AS base
ARG PRIMER_RELEASE
ARG PRIMER_COMMIT
RUN : "${PRIMER_RELEASE:?PRIMER_RELEASE build argument is not set}" \
 && : "${PRIMER_COMMIT:?PRIMER_COMMIT build argument is not set}"
RUN groupadd --gid 1000 muxes && useradd --uid 1000 --gid muxes --shell /bin/sh muxes
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY alembic.ini logging.json ./
COPY migrations/ ./migrations/
COPY primer_report/ ./primer_report/
COPY app/ ./app/
# The machine runs it on the starter set before it mounts one (primer.yaml packages).
RUN chmod 0755 app/starter/validate.py \
 && ln -s /app/app/starter/validate.py /usr/local/bin/validate-starter
# PYTHONTZPATH: no zones of the system. They are those of the package tzdata, of
# the lock: the system's leave out the old names browsers still send.
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/app" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONTZPATH="" \
    PRIMER_RELEASE="${PRIMER_RELEASE}" \
    PRIMER_COMMIT="${PRIMER_COMMIT}"

FROM base AS test
COPY requirements-dev.lock pyproject.toml ./
RUN pip install --no-cache-dir --require-hashes -r requirements-dev.lock
COPY tests/ ./tests/
USER muxes

FROM base AS grid
RUN rm -r /opt/venv
COPY --from=listens /opt/venv /opt/venv
COPY model/ ./model/
# The file is the one this version was measured with, or there is no image.
RUN python -m app.grid.model
USER muxes
CMD ["python", "-m", "app.grid"]

FROM base AS runtime
USER muxes
EXPOSE 8000
# --no-proxy-headers: the peer stays the one the system saw; who the client is,
# app/core/client_ip.py reads from the header of the machine's nginx.
CMD ["uvicorn", "--factory", "app.main:create_app", \
     "--host", "0.0.0.0", "--port", "8000", \
     "--log-config", "logging.json", "--no-proxy-headers"]
