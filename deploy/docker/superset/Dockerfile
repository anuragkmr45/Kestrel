FROM apache/superset:6.1.0-py312@sha256:477b16cf3c28bf573e6686605564bf1c680b5febac50c036d49566f5e59c4ca9 AS connector
COPY deploy/docker/superset/requirements.txt /tmp/connector.txt
RUN uv --no-config pip install --no-cache --only-binary :all: --require-hashes --no-deps \
    --python /app/.venv/bin/python --target /tmp/connector -r /tmp/connector.txt

FROM apache/superset:6.1.0-py312@sha256:477b16cf3c28bf573e6686605564bf1c680b5febac50c036d49566f5e59c4ca9 AS runtime
COPY --from=connector /tmp/connector /app/.venv/lib/python3.12/site-packages/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SUPERSET_HOME=/tmp/superset HOME=/tmp \
    SUPERSET_CONFIG_PATH=/opt/kestrel/lab_config.py KESTREL_BI=compose_synthetic
USER root
RUN install -d -m 0700 -o 1000 -g 1000 /run/kestrel/bi-private && \
    install -d -m 0750 -o 1000 -g 1000 /run/kestrel/bi-client
USER superset
RUN python -IB -c "import psycopg2, importlib.metadata as m; assert m.version('apache-superset') == '6.1.0' and m.version('psycopg2-binary') == '2.9.9'"
COPY apps/bi/lab.py apps/bi/lab_config.py checks/lab_tls.py deploy/docker/superset/entry.py /opt/kestrel/
ENTRYPOINT ["/app/.venv/bin/python", "-IB", "/opt/kestrel/entry.py"]
CMD []
