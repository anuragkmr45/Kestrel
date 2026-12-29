FROM ghcr.io/astral-sh/uv:0.9.18@sha256:5713fa8217f92b80223bc83aac7db36ec80a84437dbc0d04bbc659cae030d8c9 AS uv
FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS python
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /opt/kestrel

FROM python AS deps
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache --no-python-downloads --no-build \
    && uv pip check --offline

FROM python AS runtime
COPY --from=deps /opt/kestrel/.venv .venv
ENV PATH=/opt/kestrel/.venv/bin:$PATH
COPY src/ src/
COPY warehouse/ warehouse/
COPY contracts/ contracts/
COPY examples/agent.json examples/
COPY apps/*.py apps/
COPY apps/bi/fixture.sql apps/bi/
COPY checks/ checks/
COPY db/ db/
COPY analytics/ analytics/
RUN python -B -c "from src.kestrel.worker.pilot import PilotWorker; from apps.mock_inference import create_mock; from checks.install import MIGRATIONS"
USER 11001:11001
ENTRYPOINT ["/opt/kestrel/.venv/bin/python","-B","-m"]
CMD ["apps.runtime","api"]
