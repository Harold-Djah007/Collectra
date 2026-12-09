#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
    echo "Usage: COLLECTRA_RESTORE_CONFIRM=DOMAIN $0 DOMAIN BACKUP_ZIP"
    exit 1
fi

domain="$1"
if [[ ! "$domain" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
    echo "DOMAIN may contain only lowercase letters, digits, and hyphens."
    exit 1
fi

archive_path="$(realpath "$2")"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$here"

if [[ ! -f .env ]]; then
    echo "Missing deploy/production/.env. Copy .env.example and configure it first."
    exit 1
fi

set -a
source .env
set +a

if [[ "${COLLECTRA_RESTORE_CONFIRM:-}" != "$domain" ]]; then
    echo "Set COLLECTRA_RESTORE_CONFIRM=${domain} to confirm this restore."
    exit 1
fi

backup_root="$(realpath "${COLLECTRA_BACKUP_DIR}")"
case "$archive_path" in
    "$backup_root"/*) ;;
    *)
        echo "The archive must be stored under COLLECTRA_BACKUP_DIR."
        exit 1
        ;;
esac

python3 - "$archive_path" "$domain" <<'PYZIP'
import gzip
import json
import sys
import zipfile

archive_path, expected_domain = sys.argv[1:]
try:
    with zipfile.ZipFile(archive_path) as archive:
        damaged = archive.testzip()
        if damaged is not None:
            raise SystemExit(f"Corrupt ZIP member: {damaged}")
        if archive.namelist().count("domain.gz") != 1:
            raise SystemExit("Logical backup must contain exactly one domain.gz member.")
        with archive.open("domain.gz") as member:
            with gzip.open(member, "rt", encoding="utf-8") as domain_stream:
                archived_domain = json.load(domain_stream)
except (OSError, EOFError, ValueError, zipfile.BadZipFile):
    raise SystemExit("Unable to read the project in the logical backup.")

if not isinstance(archived_domain, dict) or archived_domain.get("name") != expected_domain:
    raise SystemExit("Logical backup project does not match the confirmed restore domain.")
PYZIP
container_path="/backups/${archive_path#"$backup_root"/}"
backup_directory="$(dirname "$archive_path")"
mapfile -d '' -t blob_archives < <(
    find "$backup_directory" -maxdepth 1 -type f -name "*-${domain}-blobs*.tar.gz" -print0
)
if (( ${#blob_archives[@]} != 1 )); then
    echo "Expected exactly one domain BlobDB archive beside the logical backup."
    exit 1
fi
blob_archive="${blob_archives[0]}"

manifest_has_checksum() {
    awk -v filename="$2" '
        {
            digest = substr($0, 1, 64)
            separator = substr($0, 65, 2)
            path = substr($0, 67)
            if (length(digest) == 64 && digest ~ /^[[:xdigit:]]+$/ &&
                (separator == "  " || separator == " *") &&
                (path == filename || path == "./" filename)) {
                matches++
            }
        }
        END { exit matches != 1 }
    ' "$1"
}

checksum_path="$backup_directory/SHA256SUMS"
if [[ -f "$checksum_path" ]]; then
    if ! manifest_has_checksum "$checksum_path" "${archive_path##*/}"; then
        echo "SHA256SUMS must contain one entry for the logical backup."
        exit 1
    fi
else
    checksum_path="$backup_directory/BLOB_SHA256SUMS"
fi

if [[ ! -f "$checksum_path" ]] || ! manifest_has_checksum "$checksum_path" "${blob_archive##*/}"; then
    echo "The checksum manifest must contain one entry for the selected BlobDB archive."
    exit 1
fi
(
    cd "$backup_directory"
    sha256sum --check --strict -- "${checksum_path##*/}"
)
tar -tzf "$blob_archive" >/dev/null

container_blob_archive="/backups/${blob_archive#"$backup_root"/}"

echo "Restoring verified domain-scoped BlobDB objects..."
docker compose exec -T --user root web \
    uv run python manage.py run_blob_import "$container_blob_archive"

echo "Loading ${domain} from the verified logical backup..."
docker compose exec -T --user root web \
    uv run python manage.py load_domain_data "$container_path"

echo "Rebuilding derived Elasticsearch indexes from restored source data..."
docker compose exec -T --user root web \
    uv run python manage.py ptop_preindex --reset

echo "Restore completed. Run ./healthcheck.sh and ./verify-domain.sh ${domain} before issuing QR codes."
