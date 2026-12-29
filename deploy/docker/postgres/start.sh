#!/bin/sh
set -eu
umask 077
[ "$#" -eq 0 ] && [ "$PGDATA" = /var/lib/postgresql/data/cluster ] && [ "$PGHOST" = /run/kestrel ] && [ "$PGPORT" = 54717 ] || exit 64
case "${KESTREL_DB:-}" in
    control|warehouse|bi) ;;
    *) echo "A synthetic database role is required" >&2; exit 64 ;;
esac
marker="kestrel-synthetic-1/$KESTREL_DB"
if [ ! -e "$PGDATA" ]; then
    initdb --no-instructions -D "$PGDATA" --username=postgres --locale=C --encoding=UTF8 \
      --data-checksums --auth-local=peer --auth-host=reject >/dev/null
    printf '%s\n' "$marker" > "$PGDATA/kestrel-instance"
fi
if [ -L "$PGDATA" ] || [ "$(cat "$PGDATA/PG_VERSION")" != 17 ] ||
   [ "$(cat "$PGDATA/kestrel-instance")" != "$marker" ]; then
    echo "Unrecognized database volume, major version or role" >&2
    exit 65
fi
exec postgres -D "$PGDATA" -k "$PGHOST" -p "$PGPORT" \
    -c listen_addresses='' -c "kestrel.instance=$KESTREL_DB" \
    -c hba_file=/opt/kestrel/pg_hba.conf -c ident_file=/opt/kestrel/pg_ident.conf \
    -c unix_socket_permissions=0777 -c max_connections=18 -c shared_buffers=96MB \
    -c work_mem=4MB -c temp_file_limit=256MB -c max_wal_size=384MB \
    -c jit=off -c log_statement=none -c log_min_error_statement=panic \
    -c log_min_messages=fatal -c log_error_verbosity=terse -c idle_in_transaction_session_timeout=30s
