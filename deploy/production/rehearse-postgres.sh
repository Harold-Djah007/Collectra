#!/usr/bin/env bash
# Run only on an approved Docker host. Input is a trusted pg_dumpall backup.
set -euo pipefail
umask 077
cd "${1:?Provide the absolute trusted backup directory}"
test -f SHA256SUMS && test -f postgres-all.sql.gz || exit 1
grep -Eq '^[[:xdigit:]]{64}  \./postgres-all\.sql\.gz$' SHA256SUMS || exit 1
sha256sum --strict --check SHA256SUMS >/dev/null
echo "Backup checksums passed"
awk '/^MemAvailable:/ {ok=($2 >= 6*1024*1024)} END {exit !ok}' /proc/meminfo ||
    { echo "STOP: less than 6 GiB available"; exit 1; }
image=$(docker image inspect --format '{{.Id}}' dimagi/docker-postgresql:14)
echo "Starting isolated PostgreSQL restore"
gzip -dc postgres-all.sql.gz | docker run --rm -i --pull never --network none \
    --user postgres --cap-drop ALL --security-opt no-new-privileges \
    --read-only --tmpfs /tmp:rw,nosuid,nodev,size=32m,mode=1777 \
    --tmpfs /var/lib/postgresql/data:rw,nosuid,nodev,size=1700m,mode=1777 \
    --cpus 0.75 --memory 2304m --memory-swap 2304m --pids-limit 128 \
    --entrypoint timeout "$image" 1200 bash -ceu '
    export PGDATA=/var/lib/postgresql/data/test PGHOST=/tmp PGUSER=restore_check_20261231
    unset PGSERVICE PGOPTIONS PGPASSWORD
    initdb -D "$PGDATA" -U "$PGUSER" --auth-local=trust --auth-host=reject >/dev/null
    pg_ctl -D "$PGDATA" -l /tmp/server.log -o "-k /tmp -c listen_addresses= -c shared_buffers=32MB -c max_wal_size=128MB -c min_wal_size=32MB" -w start >/dev/null
    psql -X -q -v ON_ERROR_STOP=1 -d postgres >/dev/null 2>/tmp/errors ||
        { echo "STOP: SQL replay failed"; exit 1; }
    n=$(psql -XAt -d postgres -c "SELECT count(*) FROM pg_database WHERE NOT datistemplate")
    test "$n" -gt 1 || { echo "STOP: no application databases"; exit 1; }
    pg_ctl -D "$PGDATA" -m fast -w stop >/dev/null
    echo "Non-template databases: $n"
'
echo "PASS: isolated PostgreSQL replay only"
