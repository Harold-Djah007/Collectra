# Safisana reporting transition

CommCare remains Safisana's official collection platform through the approved December 31, 2026 cutover. Normal Collectra operations begin January 1, 2027. The existing Power BI model and its Azure SQL objects are the reporting targets. Keep the CommCare exporter on its current schedule until the approved switch.

## Identify the current exporter and reporting contract

Power BI definitions verified on December 9 use DirectQuery for `dbo.kpi_ops`, `dbo.kpi_ops_tmp`, and `dbo.commcare_export_runs`. The export log's name and fields, including `query_file_md5`, `since_param`, `final`, `last_doc_id`, and `pagination_mode`, match the [Dimagi Data Export Tool checkpoint implementation](https://github.com/dimagi/commcare-export/blob/a8d35e0d816b1917f0c7f3878e6da15a4a24cc5c/commcare_export/checkpoint.py). Treat that as evidence of the tool family. It does not establish the deployed version, current host, scheduler, configuration or latest destination write.

Have the integration operator identify the scheduled job and export, with credentials and data removed. Record the exporter version, scheduler and timezone, source HQ project and API version, query workbook revision or checksum, export tables, checkpoint namespace, pagination mode, retry behavior, and the last completed checkpoint. Map each workbook sheet to its destination object and primary key, including any repeat groups or cases with multiple rows per form. From approved read-only SQL access, inspect object types, column sizes, precision, collation, nullability, unique keys, indexes and views or procedures used to populate the reporting objects. Inventory dependent reports, DAX measures, relationships, filters and date conventions. Compare a recent completed CommCare export with the destination watermark and counts. Use the [read-only verification runbook](safisana-launch-verification.md#azure-sql-and-power-bi).

## Rehearse changing the source

Prefer reusing the existing exporter and field mappings if the operator confirms Data Export Tool and the Collectra API proves compatible. Keep the existing query workbook as the baseline. Duplicate the job configuration in isolation and substitute the Collectra HQ base URL, synthetic project and test identity. Use the confirmed API version, pagination options and ODBC driver for the final rehearsal. Use independent checkpoints and a synthetic SQL target reconstructed from the sanitized schema and reporting definitions. Freeze the expected schema for comparison. A change of HQ URL or workbook may change which checkpoints the exporter selects, and the SQL writer can perform schema operations or replace existing keys. Review its behavior with the pinned deployed version before authorizing any write.

The repository's [first rehearsal](../deploy/local-testing/reporting/README.md) exercises the upstream exporter against a loopback synthetic HQ API and SQL Server. For the acceptance rehearsal, replace the fixture API with an isolated Collectra HQ instance and submit the test forms from an Android emulator. Use a synthetic copy of the SQL contract and evaluate the existing measure definitions against the resulting rows. This rehearsal must also cover representative form versions, cases and repeat rows, approvals or corrections if the export includes them, and a failed downstream write followed by replay. Keep test email and external integrations isolated.

Retain existing SQL keys and view and model shapes where compatible. Keep the official CommCare history through the approved receipt watermark, including migrated forms. Seed the Collectra feed from an explicitly recorded boundary and reconcile overlaps by stable source identity plus the existing destination grain. Separate indexed or modified cursors from server receipt time. Persist a checkpoint only after destination writes are durable. A retry must produce zero extra records or changed totals. Treat same-key differences as exceptions until an operator verifies the intended update. Do not blindly upsert imported history over previously exported rows. Check SQL collation and the full composite keys of repeat rows before measuring duplicates.

In the local SQL Server rehearsal, the candidate exporter reported success and advanced its checkpoint even though a SQL constraint rejected two new rows. An explicit overlapping replay from the last reconciled boundary recovered both after the test constraint was removed. Use an independent source manifest and staging readback keyed at the destination grain. Compare expected keys and mapped field values before publication, hold missing or mismatched rows, and retain the previous verified boundary on failure. Demonstrate this guard with Safisana's deployed version and schema before approving the switch.

### Run the reporting reconciliation gate

Prepare three JSON Lines files privately. Project the approved source delta independently of the exporter. Read the target immediately before staging and again after the export. The two target files must cover the same approved scope, including protected baseline rows. Check the source inventory against the agreed receipt window and record where each file came from. The gate compares the supplied inventories, so an incomplete source projection cannot establish that the export was complete.

Use the destination object name followed by the full logical key in `key`. Include the agreed reporting field projection in `values`, with the same SQL collation, timestamp and decimal normalization across the three inventories. Use exact integers, booleans, strings and JSON `null`. Encode decimal and timestamp values as canonical strings. Keep `null` distinct from empty text and include the recorded site field where the reporting contract uses it. A synthetic repeat row looks like this:

```json
{"key":["dbo.rehearsal_repeat","form-001","row-002"],"values":{"recorded_site":null,"units":12}}
```

```bash
python3 deploy/production/reconcile-submission-manifests.py --reporting-rows \
  "$source_rows" "$staging_before_rows" --after "$staging_after_rows"
```

Exit `0` means all expected rows agree. Exit `2` holds publication for a same-key source conflict or a missing, unexpected or changed staged row. Invalid manifests, including duplicate logical keys, also block authorization. The default output contains only counts. Use `--include-ids` in a private operator session when resolving individual records. On any nonzero exit, keep the previous independently verified checkpoint and hold promotion until the discrepancy is resolved and the gate passes. The command itself only reads the supplied files.

Use the location recorded on each form. A queued form survives reassignment with its original snapshot. A new form records the new site. Preserve the legacy blank where there is no recorded snapshot, and preserve deliberately unassigned separately if the reporting contract supports it. Never infer a historical site from a worker's current assignment.

## Approval checklist

| Gate | Required evidence |
| --- | --- |
| Export and reporting | Existing exporter configuration and mappings identified. Isolated Android-to-HQ-to-SQL run reads expected rows and evaluates the actual report calculations. New eligible forms contribute once. Closed-period totals and location grouping agree with the legacy baseline. No unexpected schema differences. An independent reconciliation gate detects SQL write failures even when the export job reports success. |
| Sync and reconciliation | Final CommCare receipt boundary and timezone approved. Worker roster and final sync checked. Every selected form and case change accounted for. No unexplained missing records, duplicate logical keys, divergent IDs, unexpected target records or missing required attachments. |
| Mobile and HQ | Approved Android build upgrades in place in the emulator. Saved and queued forms survive. Offline sync, retry, worker assignments and captured-site checks pass. Approved email branding, sender and notification rules checked. |
| Recovery | Current approved backup and matching BlobDB archive verified. Isolated recovery passes and recovery time fits the available rollback window. Record the recovery point, recovery time and the backup of reporting configuration. |
| Decision | Safisana, HQ and reporting owners approve the exact UTC cutoff, evidence, exception dispositions, last rollback decision time, and production actions. No production change while these approvals or evidence are outstanding. |

## December 31 sequence and rollback

1. Keep CommCare active while operators confirm final device sync and capture the last source receipt and the latest completed export checkpoint. Preserve the prior query configuration, reporting baseline and rollback instructions. Use the [final catch-up runbook](safisana-final-catch-up.md) to reconcile an overlapping export through the approved cutoff and hold divergent records for review.
2. Once the required evidence and production authorization are in place, complete the approved catch-up, reconcile the target, and stop overlapping writes to the reporting destination during the handoff. Switch the exporter source using the rehearsed configuration and independent checkpoint. Keep the current production Power BI binding and validate it against the confirmed SQL window and dashboard filters.
3. Before staff commence normal operations January 1, record the outcome and the named operator responsible for late-arriving CommCare forms. Use an approved follow-up migration and reporting ledger for those forms so they contribute once.
4. If the cutover produces a missing or duplicate row, historical drift, an unresolved location mismatch, or a failed write, stop the new exporter and retain its checkpoint, SQL write ledger and accepted Collectra submissions. Restore the prior exporter configuration and resume from the last verified CommCare checkpoint after reconciling partial writes. Keep routes and device queues intact. If operations already started, preserve the accepted data from both systems and reconcile the affected windows before retrying. Use targeted, approved repair for identified rows. Restore the database only through the agreed recovery procedure after reconciling any newer writes. Verify the prior reporting baseline before closing rollback.
