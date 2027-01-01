# Safisana final CommCare catch-up

CommCare remains the official collection platform through the approved December 31, 2026 cutover. Normal Collectra operations begin January 1, 2027. The final export starts after staff synchronize their last CommCare submissions. The Safisana lead confirms the sync cutoff, launch time, their UTC equivalents, and how to handle late syncs. Set the cutoff early enough to complete the rehearsed import and reconciliation before launch.

## Before December 31

1. Recover the exact prior CommCare export manifest and server-received watermark from the migration record. Identify the source and target projects and confirm that form instance IDs, case IDs, app and build IDs, worker IDs, and attachment references were preserved or have an approved mapping. The hard-coded totals in `verify-safisana-migration.sh` describe the earlier checkpoint. Use them only to verify that checkpoint.
2. Agree with the Safisana lead on the roster, device sync sign-off, exception owner, and a hold on source edits during the final export. Confirm whether source case edits, archive or deletion events, media changes, or worker and reference changes are in scope. Include approved changes that cannot be reconstructed from new form XML alone.
3. Verify a current Collectra backup and record the status of existing off-host protection. Check the checksum manifest, archive readability, and any existing Azure recovery point. Carry forward the earlier PostgreSQL restore result and complete the full recovery check in an approved isolated stack with the logical archive and matching BlobDB archive. Run the existing health and domain checks and record the recovery time and point achieved. The restore script rebuilds indexes and is intended for an empty recovery stack.
4. Rehearse with representative late-arriving forms, existing and new cases, attachments, exact duplicates, divergent IDs, and records already created in Collectra. Disable external notifications and integrations on the rehearsal stack. Confirm the import preserves IDs, server receipt times, case transaction ordering and attachments, and that a retry makes zero unintended changes. Select the production import method only after this rehearsal.

Before scheduling the production write window, record the UTC source watermark and its tie-breaker, the rehearsal manifest checksum, backup age and restore results, and owners for exceptions and reporting. Measure import and reconciliation time during rehearsal against the December 31, 2026 launch window and record the available rollback time. Keep the write window pending while any of that evidence is missing.

## Interim catch-up before evening sync

1. Keep CommCare collecting. In the authorized source session, capture an interim upper boundary from server receipt time when the export is taken. Include the instance ID tie-breaker or a documented overlap. Export the in-scope source forms and attachments, then inventory the corresponding Collectra scope, including Collectra-only records. If the previous export manifest is unavailable, use complete source and target inventories through the agreed scope.
2. Compare the inventories before any writes. Report source-only, equivalent, same-ID conflict and target-only counts. Hold conflicting and incomplete records. Confirm equivalent IDs, attachments and case history. Follow the backup, rehearsal and approval gates below before applying even an interim batch.
3. Record the latest independently reconciled boundary after a successful interim import. Preserve its pre-import and post-import inventories. Start the evening comparison from that verified boundary with overlap, or rerun the full scoped comparison. If the interim import is pending, carry forward the prior verified boundary. Agree on the final sync cutoff and reconcile offline arrivals before the production reporting switch.

## December 31 synchronization and export

1. Capture a sync confirmation for each worker or device and verify receipt in CommCare. Record any unreachable devices or unsent forms with the owner and disposition. Keep source queues and device data intact.
2. After the last source receipt, record the final server-received watermark and export boundary in UTC. Select by source receipt time so offline forms filled earlier are included. Use overlap with the prior watermark or a stable cursor that includes the instance ID for equal timestamps. If the previous watermark is unavailable, compare full source and target ID manifests to establish the delta. Track later arrivals for a controlled follow-up using the same comparison.
3. Preserve checksummed, access-controlled source and target manifests and exported XML and attachments. Include the source query, UTC export bounds and per-record IDs, source timestamps, form namespaces, case references and attachment hashes. Capture the current target inventories and a fresh verified backup before any authorized writes.
4. Classify records by stable identity. Add source-only records and approved source events. Skip equivalent records already present. Hold same-ID content differences, unmapped identities, missing attachments and case collisions for review. Preserve Collectra-only submissions and case activity. Use source events to distinguish approved changes from target activity; never infer a deletion simply because an ID is absent from a partial export.

## Compare submission manifests

From the repository root, prepare CSV inventories with the header `instance_id,sha256` and one row per form. Compute the fingerprint using the same approved rules on both systems. Include the form XML and attachment names and hashes in the fingerprint. Resolve known export-format differences and missing attachments privately before using the comparison. The source file covers the approved source delta. The target snapshots must cover the same complete inventory within the reconciliation scope, including Collectra-only records.

```bash
python3 deploy/production/reconcile-submission-manifests.py "$source_manifest" "$target_before_manifest"
python3 deploy/production/reconcile-submission-manifests.py "$source_manifest" "$target_before_manifest" --after "$target_after_manifest"
```

When both inventories use the existing `export_domain_forms_raw` folder layout, pass `--raw-exports` and the inventory directories in place of the CSV paths. This mode hashes the raw XML and all declared attachments and rejects incomplete inventories. Check receipt times, user and app mappings, and status separately. Compare equivalent representations when an exporter transforms XML bytes.

Once the authorized operator has captured the complete, read-only inventories, prepare a batch in an access-controlled workspace outside Git. Supply a path that does not already exist. The command creates a private directory only when the comparison has source-only forms and no same-ID conflict. It copies the complete selected form directories, checks the copied XML and attachment fingerprints, and matches each embedded XML instance ID to its folder. A retry against a refreshed, reconciled target stages zero records. Keep the raw files and command diagnostics private.

```bash
umask 077
python3 deploy/production/reconcile-submission-manifests.py --raw-exports \
  --stage-source-only "$private_batch_dir" "$source_raw_export" "$target_raw_inventory"
```

The batch is an offline rehearsal input. Validate the source receipt boundary, app and worker mapping, state, attachment references, and case transaction order independently. The raw importer can continue after a rejected form and does not guarantee case transaction order, so reconcile by stable ID and case history during rehearsal and before retrying a partial import.

The first command reports source-only, equivalent, conflicting, and target-only counts. The second checks that all source-only forms were added, pre-existing records were preserved, and no unexpected forms appeared. Use the same pre-import baseline for the final audit. To check a retry, compare the source delta against a fresh baseline taken after the first accepted import.

Exit status 2 means a same-ID conflict or post-import discrepancy needs review. Exit status 1 means the manifest is invalid or unreadable. Use `--include-ids` only in a private operator session. The comparison reads files and sends no requests to either system. Reconcile case history, source events, and reporting separately.

## Apply and reconcile

1. Obtain approval for the rehearsed import, the exact manifest, the verified backup and the write window. Apply only the approved delta. The existing `restore-domain.sh` and bulk domain loader serve recovery into an empty stack. The raw form importer submits through the receiver and needs staging proof of duplicate, case, media and side-effect behavior before it can be selected.
2. Record the outcome for each source ID. Every selected source form must be explained once as inserted, equivalent and skipped, or held for review. Compare expected and actual target changes by form namespace, receipt window, status and relevant case state. Verify stable IDs, XML and attachment hashes where byte preservation is expected, parent references and case histories. Confirm the target-only ID set and its protected records were preserved.
3. Verify XML availability with `verify-domain.sh safisana` and compare key dashboards with the reconciled source and target reports. Before cutover, rehearse the Azure SQL and Power BI trace with synthetic IDs. During the approved cutover, verify the reconciled eligible records against the live model using the documented query or refresh mode. Compare historical site values with the submitted snapshots and preserve blanks where the source had no snapshot.
4. Retain the signed manifest, backup evidence, import log, exceptions and reconciliation totals. Hold go-live approval for unexplained discrepancies, missing attachments or unresolved destructive conflicts. If an import fails, stop subsequent batches, preserve the write ledger, and reconcile the partial result before any retry or restore decision.

## Operator handoff for the interim batch

1. **Source project administrator.** In the approved Safisana workspace, use the existing authorized CommCare raw export route or request a scoped export from Dimagi. Record the actual UTC server-receipt upper bound, overlap and equal-time handling. Supply the original XML, all referenced attachments, and per-form metadata for receipt time, app and build, user, state and affected cases. Keep IDs and files private. The dashboard's form exports are analytical CSV or Excel definitions. The individual Raw XML view and ID lookup do not supply a complete bulk import package. If using the authorized Forms API, use its attachment links for the original files and document which metadata and case events it covers. Hold any form that cannot be reconstructed faithfully.
2. **Azure operator.** Run the read-only Collectra export and separate state inventory below under the existing production Compose project. Supply the configured host directory mapped to `/backups`. Record both capture times and check for target arrivals between snapshots. The stock raw export selects normal forms. The separate state inventory prevents an archived, deleted or other non-normal ID from being mistaken for a missing form. Keep both outputs on approved private storage.

```bash
set -euo pipefail
cd /srv/collectra/deploy/production
umask 077
read -r -p 'Approved host directory mapped to /backups: ' backup_root
test -d "$backup_root" && test "${backup_root#/}" != "$backup_root" || exit 1
private_dir=$(mktemp -d "${backup_root%/}/safisana-interim.XXXXXXXX") || exit 1
in_container="/backups/${private_dir##*/}"
docker compose exec -T --user root web sh -c \
  'umask 077; exec uv run --no-sync python manage.py export_domain_forms_raw safisana "$1"' \
  sh "$in_container/target-normal"
docker compose exec -T web uv run --no-sync python manage.py shell > "$private_dir/target-states.json" <<'PY'
import json
from corehq.form_processor.models import XFormInstance

manager = XFormInstance.objects
states = {kind: manager.get_form_ids_in_domain("safisana", kind)
          for kind in XFormInstance.DOC_TYPE_TO_STATE}
states["deleted"] = manager.get_deleted_form_ids_in_domain("safisana")
print(json.dumps(states, sort_keys=True))
PY
python3 -m json.tool "$private_dir/target-states.json" >/dev/null
```

3. **Migration lead.** Check that the normal-state ID list agrees with the raw inventory. Compare the approved source IDs against all target states. Hold non-normal collisions and records with missing or unclear state or case history. Run the [offline comparison and staging command](#compare-submission-manifests) on the reviewed normal source input and complete normal target inventory. The 156 report candidates are a starting point. The reconciled source-only count determines the batch.
4. **Azure operator.** Identify the latest complete backup and record its UTC recovery point. Run `./backup-domain.sh safisana` if a fresh pre-import backup is needed. Verify the checksummed logical archive, BlobDB archive and PostgreSQL dump using the [backup evidence procedure](safisana-launch-verification.md#backup-and-recovery-evidence). Use the verified restore candidate from draft PR #37 on an approved empty isolated stack, then run `./healthcheck.sh` and `./verify-domain.sh safisana` there. Return the recovery point, restore duration, health and XML results, and attachment verification. Production is the backup source. Recovery runs on the isolated stack.
5. **Migration lead and Azure operator.** Rehearse the exact staged batch there with outbound effects disabled. Compare case transaction order, attachments, receipt times, location and app and worker identity. Verify that pre-existing submissions remain intact and a retry contributes no additional records. Refresh the target baseline before the write window. The Azure operator provides or runs the rehearsed HQ execution using only the approved delta, then captures the post-import inventory for comparison. Stop on an unexplained count or history change and reconcile before retrying. Leave the reporting switch pending until its SQL and Power BI checks pass.

See the [reporting transition and rollback checklist](safisana-reporting-transition.md), [production backup and restore](../deploy/production/README.md), and [submission location tracking](submission-location-tracking.md).
