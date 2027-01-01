FROM postgres:17-bookworm@sha256:b05ed042e6779f57c6a9b67eb475035c254a7ac8b6dfb1280491aa5bd83da3b8
# Peer authentication sees the client UID in this server's namespace.
RUN set -eu; for mapping in k_bi:1000 k_http:11001 k_jobs:11002 k_setup:11003 k_qa:11004; do \
    useradd --no-log-init --no-create-home --shell /usr/sbin/nologin --uid "${mapping#*:}" "${mapping%:*}"; \
    done; install -d -m 0755 -o postgres -g postgres /run/kestrel
COPY deploy/docker/postgres/*.conf deploy/docker/postgres/start.sh /opt/kestrel/
ENV PGDATA=/var/lib/postgresql/data/cluster PGHOST=/run/kestrel PGPORT=54717
USER postgres
STOPSIGNAL SIGINT
ENTRYPOINT ["/bin/sh","/opt/kestrel/start.sh"]
CMD []
