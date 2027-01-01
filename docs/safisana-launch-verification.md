# Safisana launch verification

Run the production commands from an authorized operator session. They read production state and use existing records. Return only counts, PASS/FAIL outcomes, timestamps, and redacted error categories. Keep source IDs, worker names, site rosters, and configuration values within Safisana.

## Connect to the Azure VM

In Windows PowerShell with Azure CLI installed:

```powershell
az login
az vm show --subscription 'SafiDb-Pay-as' --resource-group safisana-hosted-apps --name collectra-prod-vm --show-details --query '{name:name,region:location,powerState:powerState,fqdn:fqdns}' -o table
$vmUser = Read-Host 'Existing authorized Ubuntu SSH username'
ssh "${vmUser}@safisana-collectra.eastus.cloudapp.azure.com"
```

Use the existing SSH authentication method and verify the host key against your approved record. On Ubuntu:

```bash
cd /srv/collectra/deploy/production
docker compose ps
docker compose images web celery celery-beat
curl -fsS --max-time 15 -o /dev/null -w 'HQ login HTTP %{http_code}\n' https://safisana-collectra.eastus.cloudapp.azure.com/accounts/login/
```

## Worker assignments and recorded form locations

The December location release is the deployed baseline in the previous migration record. Confirm its effective configuration and a new submission from an updated app build before widening the rollout.

Run the existing read-only audit and summarize without printing names:

```bash
set -o pipefail
docker compose exec -T web uv run --no-sync python manage.py audit_submission_locations safisana |
python3 -c 'import json,sys; r=json.load(sys.stdin); print(json.dumps({k:r[k] for k in ("domain","capture_enabled","active_mobile_workers","assignment_status_counts")}, indent=2))'
```

Compare to the previous 35 active workers, 12 assigned, and 23 unassigned. Review all unassigned, archived and invalid assignments privately. A current assignment passes when the worker and stable primary site ID agree with the approved roster. To perform that comparison, run the same audit without the summarizer in the private admin session. Report counts of confirmed, missing, invalid, archived and roster mismatches separately. The audit does not change worker assignments or group membership.

Verify that each configured form index has the seven keyword fields used by Submission History.

```bash
docker compose exec -T web uv run --no-sync python manage.py shell <<'PY'
import json
from corehq.apps.es.client import manager
from corehq.apps.es.const import HQ_FORMS_INDEX_NAME, HQ_FORMS_SECONDARY_INDEX_NAME
from corehq.apps.locations.submission import LOCATION_SNAPSHOT_FIELDS

indices = list(dict.fromkeys(filter(None, [HQ_FORMS_INDEX_NAME, HQ_FORMS_SECONDARY_INDEX_NAME])))
checks = []
for ordinal, index in enumerate(indices, start=1):
    mapping = manager.index_get_mapping(index, "xform") or {}
    form = mapping.get("properties", {}).get("form", {}).get("properties", {})
    fields = form.get("meta", {}).get("properties", {})
    missing = [field for field in LOCATION_SNAPSHOT_FIELDS
               if fields.get(field, {}).get("type") != "keyword"]
    checks.append({"index": ordinal, "invalid_or_missing_fields": missing})
print(json.dumps(checks))
raise SystemExit(0 if checks and all(not c["invalid_or_missing_fields"] for c in checks) else 1)
PY
```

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

A legacy or pre-update form can legitimately have blank snapshot metadata. Do not infer its historical site from the current roster. Use an Android emulator, an isolated HQ receiver, and two synthetic HQ releases that both capture location for the acceptance check. Install the older release, sync a worker at site A, and save an incomplete form and a completed unsent form offline. Apply the replacement release in place. Reassign the worker to site B, sync, and submit the reopened draft. Verify both old forms record site A, one new form records site B, and each instance ID has exactly one accepted submission. Confirm synced cases and draft answers survive the upgrade. Record the APK and both HQ build versions with the test results.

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

On Ubuntu, list the scheduler and identify the newest backup with a completion manifest. Run checksum verification during a low-load period as it reads the full archives. Compare with the prior backup evidence held in the migration record if needed.

```bash
systemctl list-timers --all 'collectra-backup@safisana.timer' 'collectra-monitor@safisana.timer'
systemctl show collectra-backup@safisana.service -p Result -p ExecMainStatus -p ExecMainExitTimestamp
systemctl show collectra-backup@safisana.timer -p ActiveState -p UnitFileState -p LastTriggerUSec -p NextElapseUSecRealtime
read -r -p 'Approved COLLECTRA_BACKUP_DIR (absolute host path): ' backup_root
sudo bash -s -- "$backup_root" <<'BASH'
set -euo pipefail
root=$1
[[ "$root" = /* && -d "$root" ]] || { echo 'FAIL: invalid backup directory'; exit 1; }
latest=$(
  find "$root" -mindepth 2 -maxdepth 2 -type f -path "$root/safisana-*/SHA256SUMS" -printf '%h\n' |
    LC_ALL=C sort | tail -n 1
)
test -n "$latest" || { echo 'FAIL: no completed backup manifest'; exit 1; }
cd "$latest"
printf 'Latest completed directory: %s\n' "${PWD##*/}"
sha256sum --strict --check --quiet SHA256SUMS
shopt -s nullglob
domain=(data-dump-safisana-*.zip)
blobs=(*-safisana-blobs*.tar.gz)
test "${#domain[@]}" -eq 1 || { echo 'FAIL: expected one domain archive'; exit 1; }
test "${#blobs[@]}" -eq 1 || { echo 'FAIL: expected one BlobDB archive'; exit 1; }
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

If Safisana already has approved Azure VM protection for Collectra, discover the vault and inspect its protected item in PowerShell. If backup is configured under a different subscription or provider, use its approved inventory. Azure VM disk IDs provide the list to compare against the recovery scope.

```powershell
az vm show --subscription 'SafiDb-Pay-as' -g safisana-hosted-apps -n collectra-prod-vm --query '{osDisk:storageProfile.osDisk.managedDisk.id,dataDisks:storageProfile.dataDisks[].managedDisk.id}' -o json
az backup vault list --subscription 'SafiDb-Pay-as' --query '[].{vault:name,resourceGroup:resourceGroup,location:location}' -o table
$vaultSubscription = Read-Host 'Confirmed vault subscription ID'
$vault = Read-Host 'Confirmed Recovery Services vault name'
$vaultRg = Read-Host 'Vault resource group'
az backup item list --subscription $vaultSubscription -g $vaultRg -v $vault --backup-management-type AzureIaasVM --query "[?properties.friendlyName=='collectra-prod-vm'].{item:name,container:properties.containerName,status:properties.protectionStatus,lastBackup:properties.lastBackupTime}" -o table
$container = Read-Host 'Exact container name from the protected item'
$item = Read-Host 'Exact protected item name'
az backup recoverypoint list --subscription $vaultSubscription -g $vaultRg -v $vault --container-name $container --item-name $item --backup-management-type AzureIaasVM --query 'reverse(sort_by(@, &properties.recoveryPointTime))[:5].{point:name,time:properties.recoveryPointTime,type:properties.recoveryPointType}' -o table
```

Record the UTC recovery point, coverage of data and application volumes, and the existing off-host backup status. Off-host transfers remain on hold under the prior operating decision. Carry forward the earlier isolated PostgreSQL restore result for its recorded backup. The remaining application recovery check uses the logical archive and matching BlobDB objects in an existing approved isolated environment. After restoring, verify services and domain XML and record the time and recovery point achieved. See [production recovery](../deploy/production/README.md) and [final catch-up](safisana-final-catch-up.md).

## Azure SQL and Power BI

Reuse the existing Power BI semantic model and reports for the December 31 cutover. Before cutover, identify the exact source tables or views the model queries. Use approved read-only SQL access to check the Collectra landing data against the columns, types, keys, dates, and filters the model expects. If the current reporting objects can serve that data, retain the existing Power BI connection and refresh schedule. If mappings are required, rehearse them in isolation and review the rollback before an approved production change. Preserve CommCare history through the agreed cutoff and verify that any overlapping submissions are counted once. Compare a closed CommCare reporting period before and after the switch.

Use the [reporting transition checklist](safisana-reporting-transition.md) for exporter discovery, the synthetic test plan, acceptance criteria and rollback.

The model definitions directly map `kpi_ops`, `kpi_ops_tmp`, and `commcare_export_runs` to same-named `dbo` objects in DirectQuery mode. Check the SQL catalog for their object types and dependencies. Check `dbo.kpi_ops_hori` if the catalog or a dependent report confirms its role.

From PowerShell, confirm the existing Azure SQL database and retention policies using the approved reporting subscription.

```powershell
$sqlSubscription = Read-Host 'Reporting subscription ID'
$sqlRg = Read-Host 'Azure SQL resource group'
$sqlServer = Read-Host 'Azure SQL logical server name'
$sqlDatabase = Read-Host 'Reporting database name'
az sql db show --subscription $sqlSubscription -g $sqlRg -s $sqlServer -n $sqlDatabase --query '{database:name,status:status,region:location,earliestRestoreDate:earliestRestoreDate}' -o table
az sql db str-policy show --subscription $sqlSubscription -g $sqlRg -s $sqlServer -n $sqlDatabase -o table
az sql db ltr-policy show --subscription $sqlSubscription -g $sqlRg -s $sqlServer -n $sqlDatabase -o table
```

In DBeaver, use the existing read-only account on the authorized reporting database. Its current scope is `dbo.kpi_ops`, `dbo.kpi_ops_hori`, and `dbo.cc_morning_checks`. `cc_morning_checks` is a candidate landing or reporting object. The name alone does not confirm its source workbook or its relationship to the Collectra Morning Checks Daily form. Inspect visible columns and declared keys first. A view may have no declared key, so confirm its grain with the owner.

```sql
SELECT DB_NAME() AS connected_database;

SELECT s.name AS schema_name, o.name AS object_name, o.type_desc,
       c.column_id, c.name AS column_name, TYPE_NAME(c.user_type_id) AS data_type,
       c.max_length AS max_bytes, c.precision, c.scale, c.is_nullable, c.collation_name
FROM sys.objects AS o
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
LEFT JOIN sys.columns AS c ON c.object_id = o.object_id
WHERE s.name = N'dbo'
  AND o.name IN (N'kpi_ops', N'kpi_ops_hori', N'cc_morning_checks')
ORDER BY o.name, c.column_id;

SELECT o.name AS object_name, i.name AS index_name, i.is_primary_key,
       i.has_filter, ic.key_ordinal, c.name AS key_column
FROM sys.objects AS o
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
JOIN sys.indexes AS i ON i.object_id = o.object_id
JOIN sys.index_columns AS ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id
JOIN sys.columns AS c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
WHERE s.name = N'dbo' AND o.name IN (N'kpi_ops', N'kpi_ops_hori', N'cc_morning_checks')
  AND i.is_unique = 1 AND i.is_disabled = 0 AND ic.key_ordinal > 0
ORDER BY o.name, i.name, ic.key_ordinal;
```

If this account already has permission to see definitions for those objects, read them using the same scope. A null definition or unavailable catalog result is unresolved metadata. Ask the owner for the sanitized definition in that case. Use confirmed receipt and ingestion columns for aggregate timing and counts. A receipt timestamp can describe source activity without identifying which job wrote the row.

```sql
SELECT o.name AS object_name, OBJECT_DEFINITION(o.object_id) AS visible_definition
FROM sys.objects AS o
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
WHERE s.name = N'dbo' AND o.name IN (N'kpi_ops', N'kpi_ops_hori', N'cc_morning_checks')
  AND o.type = 'V';
```

The current account has no SELECT access to `dbo.commcare_export_runs` or `dbo.kpi_ops_tmp`. For exporter discovery, use the [authorized scheduler and owner routes](safisana-reporting-transition.md#locate-the-job-and-workbook-with-existing-access). The following optional export-log query is for an operator who already has SELECT on the log. Ask for the workbook name and hash plus the completed run time and destination. Confirm the timestamp format before treating the log's text sort order as chronological. Compare the result against the documented destination watermark. A completed log entry alone cannot establish that new submissions landed.

```sql
SELECT TOP (10) [time_of_run], [table_name], [final], [query_file_name], [query_file_md5]
FROM dbo.commcare_export_runs
WHERE [time_of_run] IS NOT NULL
ORDER BY [time_of_run] DESC;
```

Catalog visibility depends on permissions, and pipelines can rename fields. Confirm the ingestion job, actual field map, source project and last successful watermark with its owner. Substitute the verified identifiers in this sample, then supply the same synthetic instance ID accepted by the isolated HQ for the pre-cutover trace. The first query assumes a one-row-per-form landing object. If the table has a different grain, use its documented distinct key.

```sql
SET LOCK_TIMEOUT 5000;
DECLARE @instance_id nvarchar(128) = N'<synthetic HQ instance ID>';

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

For each relevant reporting object, compare the submission's expected contribution at the object's existing grain. Substitute the verified time and site columns and repeat for `dbo.kpi_ops_hori` if its reporting role is confirmed. Use the view's documented reporting timezone and grain. Where a view exposes an approved aggregate value, compare that measure alongside the row count. Preserve the current KPI definitions and record whether each view uses historical recorded location, current location, or neither. Perform a similar check for a legacy submission with no snapshot.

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

Use the existing approved Power BI identity to inspect the model and its refresh history. If Azure CLI lacks delegated read scopes, use the authorized Power BI Service session.

```powershell
$workspaceId = [guid](Read-Host 'Approved Power BI workspace GUID')
$datasetId = [guid](Read-Host 'Approved semantic model GUID')
$pbiResource = 'https://analysis.windows.net/powerbi/api'
$modelUrl = "https://api.powerbi.com/v1.0/myorg/groups/$workspaceId/datasets/$datasetId"
az rest --method get --resource $pbiResource --url $modelUrl --query '{id:id,refreshable:isRefreshable}' -o json
az rest --method get --resource $pbiResource --url "$modelUrl/datasources" --query 'value[].{type:datasourceType}' -o table
az rest --method get --resource $pbiResource --url ($modelUrl + '/refreshes?$top=10') --query 'value[].{status:status,start:startTime,end:endTime,type:refreshType}' -o table
```

In Power BI Service, open the confirmed workspace and semantic model. Inspect lineage, data-source bindings, refresh history and the existing measures without triggering a refresh. For Import, use a successful refresh after the SQL ingestion timestamp. For DirectQuery, check the live report against the same SQL window and filters. Compare one eligible form or its expected aggregate contribution across HQ, landing data, the existing views, and the report. Also compare a closed historical interval against the approved figures. Record refresh time, expected and actual counts, and any unmatched or duplicate records without sharing raw IDs. Escalate missing mappings to the pipeline owner before proposing model or view changes.
