# Safisana launch verification

Run the production commands from an authorized operator session. They read production state and use existing records. Return only counts, PASS/FAIL outcomes, timestamps, and redacted error categories. Keep source IDs, worker names, site rosters, and configuration values within Safisana.

## Connect to the Azure VM

In Windows PowerShell with Azure CLI installed:

```powershell
az login
az account set --subscription 'SafiDb-Pay-as'
az vm show --resource-group safisana-hosted-apps --name collectra-prod-vm --show-details --query '{name:name,region:location,powerState:powerState,fqdn:fqdns}' -o table
$vmUser = Read-Host 'Existing authorized Ubuntu SSH username'
ssh "${vmUser}@safisana-collectra.eastus.cloudapp.azure.com"
```

Use the existing SSH authentication method and verify the host key against your approved record. On Ubuntu:

```bash
cd /srv/collectra/deploy/production
docker compose ps
curl -fsS --max-time 15 -o /dev/null -w 'HQ login HTTP %{http_code}\n' https://safisana-collectra.eastus.cloudapp.azure.com/accounts/login/
```

## Worker assignments and recorded form locations

Run the existing read-only audit and summarize without printing names:

```bash
set -o pipefail
docker compose exec -T web uv run --no-sync python manage.py audit_submission_locations safisana |
python3 -c 'import json,sys; r=json.load(sys.stdin); print(json.dumps({k:r[k] for k in ("domain","capture_enabled","active_mobile_workers","assignment_status_counts")}, indent=2))'
```

Compare to the previous 35 active workers, 12 assigned, and 23 unassigned. Review all unassigned, archived and invalid assignments privately. A current assignment passes when the worker and stable primary site ID agree with the approved roster. To perform that comparison, run the same audit without the summarizer in the private admin session. Report counts of confirmed, missing, invalid, archived and roster mismatches separately. The audit does not change worker assignments or group membership.

Use approved existing submissions with expected site codes independently established from the collection evidence. In the Ubuntu terminal, enter one ID and expected site code at a time. For a site-bearing form, success requires project membership, completed processing, an assigned snapshot with schema version 1, and a matching code.

```bash
read -r -p 'Existing authorized submission ID: ' CHECK_FORM_ID
read -r -p 'Expected site code at form start: ' CHECK_SITE_CODE
docker compose exec -T -e CHECK_FORM_ID="$CHECK_FORM_ID" -e CHECK_SITE_CODE="$CHECK_SITE_CODE" web uv run --no-sync python manage.py shell <<'PY'
import json
import os
from corehq.form_processor.exceptions import XFormNotFound
from corehq.form_processor.models import XFormInstance

try:
    form = XFormInstance.objects.get_form(os.environ["CHECK_FORM_ID"])
except XFormNotFound:
    raise SystemExit("FAIL: submission not found")
if form.domain != "safisana":
    raise SystemExit("FAIL: project mismatch")
meta = form.form_data.get("meta") or {}
if not isinstance(meta, dict):
    raise SystemExit("FAIL: missing or malformed metadata")
checks = {
    "processed": bool(form.initial_processing_complete) and not form.is_archived,
    "assigned": meta.get("collectra_location_status") == "assigned",
    "schema_v1": str(meta.get("collectra_location_schema_version")) == "1",
    "site_id_present": bool(meta.get("collectra_location_id")),
    "site_code_matches": bool(os.environ["CHECK_SITE_CODE"]) and
        meta.get("collectra_location_site_code") == os.environ["CHECK_SITE_CODE"],
}
print(json.dumps(checks))
raise SystemExit(0 if all(checks.values()) else 1)
PY
unset CHECK_FORM_ID CHECK_SITE_CODE
```

A legacy or pre-update form can legitimately have blank snapshot metadata. Do not infer its historical site from the current roster. Use controlled synthetic forms to prove that an offline saved form retains site A after a reassignment and that a new form records site B after sync.

## Effective email configuration

Run against each active Django mail-producing service. This checks the configured administrator, sender, backend, TLS and branding, and flags an administrator or sender using Gmail. Some deployments intentionally use a relay different from the visible `From` domain.

```bash
for service in web celery celery-beat; do
  printf '%s\n' "$service"
  docker compose exec -T "$service" uv run --no-sync python manage.py shell <<'PY'
import json
from email.utils import parseaddr
from django.conf import settings

expected = "harold.djah@safisana.org"
admins = [parseaddr(address)[1].lower() for _, address in settings.ADMINS]
sender = parseaddr(settings.DEFAULT_FROM_EMAIL)[1].lower()
server_sender = parseaddr(settings.SERVER_EMAIL)[1].lower()
print(json.dumps({
    "company_admin_configured": expected in admins,
    "admin_recipient_count": len(admins),
    "sender_is_intended_company_address": sender == expected,
    "server_sender_matches_visible_sender": server_sender == sender,
    "gmail_admin_or_sender": any(a.endswith(("@gmail.com", "@googlemail.com"))
                                for a in [*admins, sender, server_sender]),
    "smtp_enabled": settings.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend",
    "smtp_relay_configured": bool(getattr(settings, "EMAIL_SMTP_HOST", "")),
    "smtp_tls": bool(settings.EMAIL_USE_TLS),
    "collectra_subject_branding": settings.EMAIL_SUBJECT_PREFIX == "[Collectra] ",
}))
PY
done
```

Compare the effective sender and relay with the approved configuration privately. A different approved relay sender can be valid. Account alerts issued by Google or Azure are outside Django's mail settings. Identify the sender and alert category from already received messages before proposing any notification policy change. The check sends no mail.

## Backup and recovery evidence

On Ubuntu, list the scheduler and identify the newest backup with a completion manifest. Run checksum verification during a low-load period as it reads the full archives. Repeat with the November 30 known backup if needed.

```bash
systemctl list-timers --all 'collectra-backup@safisana.timer' 'collectra-monitor@safisana.timer'
systemctl show collectra-backup@safisana.service -p Result -p ExecMainStatus -p ExecMainExitTimestamp
systemctl show collectra-backup@safisana.timer -p ActiveState -p UnitFileState -p LastTriggerUSec -p NextElapseUSecRealtime
sudo bash <<'BASH'
set -euo pipefail
root=/srv/collectra-data/backups
latest=$(
  find "$root" -mindepth 2 -maxdepth 2 -type f -path "$root/safisana-*/SHA256SUMS" -printf '%h\n' |
    sort | tail -n 1
)
test -n "$latest" || { echo 'FAIL: no completed backup manifest'; exit 1; }
cd "$latest"
printf 'Latest completed directory: %s\n' "${PWD##*/}"
sha256sum --strict --check --quiet SHA256SUMS
shopt -s nullglob
domain=(data-dump-safisana-*.zip)
blobs=(*-safisana-blobs*.tar.gz)
test "${#domain[@]}" -eq 1 && test "${#blobs[@]}" -eq 1
for component in "postgres-all.sql.gz" "${domain[0]}" "${blobs[0]}"; do
  test -s "$component"
  awk -v component="$component" '$2 == component || $2 == "./" component { found=1 } END { exit !found }' SHA256SUMS
done
gzip -t postgres-all.sql.gz
tar -tzf "${blobs[0]}" >/dev/null
python3 - "${domain[0]}" <<'PYZIP'
from sys import argv
from zipfile import ZipFile
with ZipFile(argv[1]) as archive:
    if archive.testzip() is not None:
        raise SystemExit("FAIL: unreadable logical ZIP member")
PYZIP
echo 'PASS: three backup components are present, checksummed and readable'
BASH
```

In PowerShell, discover Azure Recovery Services vaults and inspect a confirmed protected item. If backup is configured under a different subscription or provider, use its approved inventory. Azure VM disk IDs provide the list to compare against the recovery scope.

```powershell
az vm show -g safisana-hosted-apps -n collectra-prod-vm --query '{osDisk:storageProfile.osDisk.managedDisk.id,dataDisks:storageProfile.dataDisks[].managedDisk.id}' -o json
az backup vault list --query '[].{vault:name,resourceGroup:resourceGroup,location:location}' -o table
$vault = Read-Host 'Confirmed Recovery Services vault name'
$vaultRg = Read-Host 'Vault resource group'
az backup item list -g $vaultRg -v $vault --backup-management-type AzureIaasVM --query "[?properties.friendlyName=='collectra-prod-vm'].{item:name,container:properties.containerName,status:properties.protectionStatus,lastBackup:properties.lastBackupTime}" -o table
$container = Read-Host 'Exact container name from the protected item'
$item = Read-Host 'Exact protected item name'
az backup recoverypoint list -g $vaultRg -v $vault --container-name $container --item-name $item --backup-management-type AzureIaasVM --query 'reverse(sort_by(@, &properties.recoveryPointTime))[:5].{point:name,time:properties.recoveryPointTime,type:properties.recoveryPointType}' -o table
```

Record recovery-point UTC time, coverage of data and application volumes, off-host copy verification, and the latest isolated restore result. Checksums verify the artifacts. Recovery readiness also requires a verified restore into an existing approved isolated environment, with the logical archive and matching BlobDB objects, service checks, domain XML checks, and measured recovery time and recovery point. See [production recovery](../deploy/production/README.md) and [final catch-up](safisana-final-catch-up.md).

## Azure SQL and Power BI

In DBeaver, use the existing read-only account on the authorized reporting database. Confirm the view contract and look for the actual ingestion table and its available correlation and location columns.

```sql
SELECT DB_NAME() AS connected_database;

SELECT s.name AS schema_name, v.name AS view_name, c.column_id,
       c.name AS column_name, TYPE_NAME(c.user_type_id) AS data_type
FROM sys.views AS v
JOIN sys.schemas AS s ON s.schema_id = v.schema_id
JOIN sys.columns AS c ON c.object_id = v.object_id
WHERE s.name = N'dbo' AND v.name IN (N'kpi_ops', N'kpi_ops_hori')
ORDER BY v.name, c.column_id;

SELECT OBJECT_NAME(d.referencing_id) AS reporting_view,
       d.referenced_database_name, d.referenced_schema_name, d.referenced_entity_name
FROM sys.sql_expression_dependencies AS d
WHERE d.referencing_id IN (OBJECT_ID(N'dbo.kpi_ops'), OBJECT_ID(N'dbo.kpi_ops_hori'))
ORDER BY reporting_view, d.referenced_schema_name, d.referenced_entity_name;

SELECT s.name AS schema_name, o.name AS object_name, c.name AS column_name
FROM sys.columns AS c
JOIN sys.objects AS o ON o.object_id = c.object_id
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
WHERE o.type IN ('U', 'V')
  AND (c.name LIKE N'collectra[_]location[_]%' OR c.name IN
       (N'form_id', N'instance_id', N'submission_id', N'received_on', N'ingested_at'))
ORDER BY s.name, o.name, c.column_id;
```

Catalog visibility depends on permissions, and pipelines can rename fields. Confirm the ingestion job, actual field map, source project and last successful watermark with its owner. Substitute the verified identifiers in this sample, then supply the same authorized instance ID checked in HQ. The first query assumes a one-row-per-form landing object. If the table has a different grain, use its documented distinct key.

```sql
DECLARE @instance_id nvarchar(128) = N'<existing authorized HQ instance ID>';

SELECT COUNT_BIG(*) AS matching_rows,
       MIN([received_on]) AS earliest_source_receipt,
       MAX([ingested_at]) AS latest_ingestion
FROM [verified_schema].[verified_form_landing_table]
WHERE [instance_id] = @instance_id;

SELECT [collectra_location_id], [collectra_location_site_code],
       [collectra_location_status], [collectra_location_schema_version]
FROM [verified_schema].[verified_form_landing_table]
WHERE [instance_id] = @instance_id;
```

For each reporting view, compare the submission's expected contribution at the view's existing grain. Substitute the verified time and site columns and repeat for `dbo.kpi_ops_hori`. Use the view's documented reporting timezone and grain. Where a view exposes an approved aggregate value, compare that measure alongside the row count. Preserve the current KPI definitions and record whether each view uses historical recorded location, current location, or neither. Perform a similar check for a legacy submission with no snapshot.

```sql
SET LOCK_TIMEOUT 5000;
DECLARE @from_utc datetime2(0) = '2026-12-08T00:00:00';
DECLARE @to_utc   datetime2(0) = '2026-12-09T00:00:00';
DECLARE @site nvarchar(128) = N'<approved reporting site key>';

SELECT COUNT_BIG(*) AS rows_at_existing_view_grain
FROM dbo.kpi_ops
WHERE [verified_time_column] >= @from_utc
  AND [verified_time_column] < @to_utc
  AND [verified_site_column] = @site;
```

In Power BI Service, open the confirmed workspace and semantic model. Inspect lineage, data-source bindings, refresh history and the existing measures without triggering a refresh. For Import, use a successful refresh after the SQL ingestion timestamp. For DirectQuery, check the live report against the same SQL window and filters. Compare one eligible form or its expected aggregate contribution across HQ, landing data, the existing views, and the report. Also compare a closed historical interval against the approved figures. Record refresh time, expected and actual counts, and any unmatched or duplicate records without sharing raw IDs. Escalate missing mappings to the pipeline owner before proposing model or view changes.
