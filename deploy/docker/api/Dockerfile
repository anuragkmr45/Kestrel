FROM ghcr.io/astral-sh/uv:0.9.18@sha256:5713fa8217f92b80223bc83aac7db36ec80a84437dbc0d04bbc659cae030d8c9 AS uv
FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS python
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /opt/kestrel

FROM python AS deps
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache --no-python-downloads --no-build \
    && uv pip check --offline

FROM python AS application
COPY --from=deps /opt/kestrel/.venv .venv
ENV PATH=/opt/kestrel/.venv/bin:$PATH
COPY --chmod=u=rwX,go=rX src/ src/
COPY --chmod=u=rwX,go=rX warehouse/ warehouse/
COPY --chmod=u=rwX,go=rX contracts/ contracts/
COPY --chmod=u=rwX,go=rX examples/agent.json examples/
COPY --chmod=u=rwX,go=rX apps/*.py apps/
COPY --chmod=u=rwX,go=rX apps/bi/*.sql apps/bi/
# Keep the journey in the tests stage. Its three final COPY layers are
# compared to the pinned inputs before accepting an offline image.
COPY --chmod=u=rwX,go=rX checks/identities.py checks/install.py checks/catalogue.py \
    checks/isolated_pg.py checks/bi_visibility.py checks/lab_tls.py checks/bi_grants.py checks/
COPY --chmod=u=rwX,go=rX db/ db/
COPY --chmod=u=rwX,go=rX analytics/ analytics/
RUN install -d -m 0755 -o 11001 -g 11001 /run/kestrel/http
RUN install -d -m 0700 -o 11001 -g 11001 /run/kestrel/qa
RUN install -d -m 0700 -o 11002 -g 11002 /run/kestrel/mock
RUN install -d -m 0750 -o 11001 -g 11002 /run/kestrel/bi-internal && \
    install -d -m 0750 -o 11001 -g 1000 /run/kestrel/bi-approvals
USER 11001:11001
RUN python -B -c "from src.kestrel.worker.pilot import PilotWorker; from apps.mock_inference import create_mock; from checks.install import MIGRATIONS"
ENTRYPOINT ["/opt/kestrel/.venv/bin/python","-B","-m"]
CMD ["apps.runtime","api"]

FROM application AS tests
COPY --chmod=u=rwX,go=rX checks/journey.py checks/
COPY --chmod=u=rwX,go=rX eval/sales/v1/critical.json eval/sales/v1/families.json eval/sales/v1/SHA256SUMS eval/sales/v1/
COPY --chmod=u=rwX,go=rX scripts/validation/compose_core.py scripts/validation/project.py scripts/validation/service.py scripts/validation/
CMD ["scripts.validation.service"]

FROM application AS runtime
