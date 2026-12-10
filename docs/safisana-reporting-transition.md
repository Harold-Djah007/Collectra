# Safisana reporting transition

CommCare remains Safisana's official collection platform through the approved December 31, 2026 cutover. Normal Collectra operations begin January 1, 2027. The existing Power BI model and its Azure SQL objects are the reporting targets. Keep the CommCare exporter on its current schedule until the approved switch.

## Identify the current exporter and reporting contract

Power BI definitions verified on December 9 use DirectQuery for `dbo.kpi_ops`, `dbo.kpi_ops_tmp`, and `dbo.commcare_export_runs`. The export log's name and fields, including `query_file_md5`, `since_param`, `final`, `last_doc_id`, and `pagination_mode`, match the [Dimagi Data Export Tool checkpoint implementation](https://github.com/dimagi/commcare-export/blob/a8d35e0d816b1917f0c7f3878e6da15a4a24cc5c/commcare_export/checkpoint.py). Treat that as evidence of the tool family. It does not establish the deployed version, current host, scheduler, configuration or latest destination write.

Have the integration operator identify the scheduled job and export, with credentials and data removed. Record the exporter version, scheduler and timezone, source HQ project and API version, query workbook revision or checksum, export tables, checkpoint namespace, pagination mode, retry behavior, and the last completed checkpoint. Map each workbook sheet to its destination object and primary key, including any repeat groups or cases with multiple rows per form. From approved read-only SQL access, inspect object types, column sizes, precision, collation, nullability, unique keys, indexes and views or procedures used to populate the reporting objects. Inventory dependent reports, DAX measures, relationships, filters and date conventions. Compare a recent completed CommCare export with the destination watermark and counts. Use the [read-only verification runbook](safisana-launch-verification.md#azure-sql-and-power-bi).

### Locate the job and workbook with existing access

The Safisana read-only account can select `dbo.cc_morning_checks`, `dbo.kpi_ops`, and `dbo.kpi_ops_hori`. It cannot select the export log or `dbo.kpi_ops_tmp`. Use the scoped SQL catalog checks for column types and visible keys or view definitions. `dbo.cc_morning_checks` and the recovered Collectra [Morning Checks Daily form](../deploy/local-testing/recovery/processing-plant/morning-checks-daily.xml) give the operator search terms. A similar name does not prove a sheet-to-table or form mapping.

1. In the CommCare HQ source project, open **Users**, then check **Web Users** for the account labelled **CommCare Export Tool**. If the account was found in another user list, record the account type given there. Note its exact login privately, project, role and status if visible. The account is a lead for the export job's identity. Dimagi's [external CLI](https://github.com/dimagi/commcare-export/blob/a8d35e0d816b1917f0c7f3878e6da15a4a24cc5c/docs/cli-usage.md) takes the login, source project and query file as separate arguments. An account record or web login time cannot verify an export run. Match the identity to the latest executed job or its sanitized authentication configuration. Leave the account and credentials unchanged.
2. In **Azure Portal → All resources**, use the existing reporting subscription and resource group as starting points. Inspect run history for candidate resources already visible to the operator. Use **Data Factory Studio → Monitor → Pipeline runs / Trigger runs** or **Automation Account → Jobs → Runbook** if those services exist. Match the last completed run to the source project and Azure SQL destination, then follow the configured action to the workbook argument. If the job runs on a VM or external integration host, ask its operator for the Windows Task Scheduler task or Linux cron/systemd job definition and the latest completed run. The workbook can live outside Azure. Keep secrets and unredacted execution logs in the approved environment. [Data Factory monitoring](https://learn.microsoft.com/en-us/azure/data-factory/monitor-visually) · [Automation job history](https://learn.microsoft.com/en-us/azure/automation/automation-runbook-execution)
3. If the host is still unknown and Azure SQL auditing is already enabled, an authorized audit reader can look for the writer's application name or client identifier and UTC write times around an export window. Correlate those clues with run history. Azure SQL auditing is optional evidence and can be incomplete. Keep auditing and access settings unchanged. [Azure SQL auditing](https://learn.microsoft.com/en-us/azure/azure-sql/database/auditing-overview?view=azuresql)
4. Request a sanitized job definition and a copy of the workbook that the job references. Record the owning team, scheduler name and location, trigger and timezone, exporter version, working directory, command options with credentials removed, source project and account, destination objects, workbook path or artifact version, and latest successful run ID and UTC time. Request its checkpoint or watermark and the count written, when available. If the job takes a versioned workbook from an approved shared folder, release artifact or storage location, use that exact version. Record its SHA-256 for handover. The operator can compare the original file's MD5 to the completed export's recorded workbook hash, if already authorized to inspect the log. A sanitized copy can have different bytes, so retain the evidence linking it to the deployed version privately.
5. Cross-check the workbook's sheets against the allowed SQL catalog objects and the existing model's read-only source bindings, measures and relationships. Power BI lineage identifies downstream dependencies and does not establish the export scheduler or its workbook. If a required definition or mapping falls outside the current account's access, request a sanitized excerpt from the owner. Keep the denied objects outside the current account's queries.

Record the source form namespace and field path, workbook sheet and filters, SQL object and column, grain and key, conversion or null rule, and dependent Power BI measure or filter for each mapped field. Compare the source form contract and canonical values against the deployed workbook and destination metadata before starting the exact-mapping rehearsal.

### Minimum evidence from the integration administrator

| Evidence | What the administrator needs to provide |
| --- | --- |
| Deployed job | Its scheduler and task name, owner who can pause and resume it, trigger and timezone, a redacted command or job configuration, and the deployed exporter version. Confirm whether the job uses the identified CommCare account, and which source project and SQL destination it uses. |
| Mapping and version | The exact deployed query workbook or an equivalent sanitized mapping tied to its version. Include sheet-to-object mappings, output keys and grain, filters and conversions, and SQL column or view definitions unavailable to the read-only account. Include any downstream transformations the job invokes and their effect on the existing reports. |
| Cutover and rollback boundary | Evidence of the latest completed run and its UTC time, the associated source cursor or cutoff and destination row count or watermark, and how the owner resumes from the last independently verified boundary. Confirm who will run the final CommCare export and approve the handoff to Collectra. |

The account identity and reporting database were confirmed by the project owner. The owner's Azure audit request returned HTTP 403, the export log denied SELECT, and no scheduler was visible with the owner's Azure access. Request sanitized evidence from an existing authorized operator. Credentials and raw submissions are not required for this handover. Use the existing model definitions and approved isolated targets for acceptance.

### Prepare the exact mapping

Use the existing Power BI bindings as the downstream baseline. Keep these evidence levels separate when reviewing the workbook:

| SQL object | Verified | Still to establish |
| --- | --- | --- |
| `dbo.kpi_ops` | Existing Power BI DirectQuery binding | Workbook input or upstream SQL dependency, row grain and measure lineage |
| `dbo.kpi_ops_tmp` | Existing Power BI DirectQuery binding | Owner-provided definition and role in the job |
| `dbo.commcare_export_runs` | Existing Power BI DirectQuery binding and DET checkpoint field pattern | Completed-run evidence and deployed cursor semantics from the operator |
| `dbo.kpi_ops_hori` | Read-only access confirmed | SQL dependencies, grain and report usage |
| `dbo.cc_morning_checks` | Read-only access confirmed | Workbook sheet and form namespace, including any relationship to the Morning Checks Daily candidate |

When the `.xlsx` arrives, run the [offline workbook inventory](../deploy/local-testing/reporting/README.md#inventory-the-export-workbook) using the deployed DET version and applicable job options. Match the workbook hash or sanitized copy to the administrator's evidence. For each output column, record the workbook sheet and compiled expression, CommCare and Collectra namespaces and paths, destination schema and column, SQL type and null rule, the full logical key, and the downstream report measure or filter. Compare exact identifiers, lengths, precision and collation against the authorized SQL metadata. Confirm which export outputs and downstream transforms are added by the job outside the workbook. Review filters explicitly so a different form version, namespace or status cannot disappear silently.

Record the receipt cutoff and exporter cursor separately, with their timestamp resolution, timezone and tie handling. Use the administrator's independently verified checkpoint as the replay baseline. Retain the exact field and key mapping privately until the operator confirms the workbook and destination contract. The verified object names above do not determine the upstream mapping.

## Rehearse changing the source

Prefer reusing the existing exporter and field mappings if the operator confirms Data Export Tool and the Collectra API proves compatible. Keep the existing query workbook as the baseline. Duplicate the job configuration in isolation and substitute the Collectra HQ base URL, synthetic project and test identity. Use the confirmed API version, pagination options and ODBC driver for the final rehearsal. Use independent checkpoints and a synthetic SQL target reconstructed from the sanitized schema and reporting definitions. Freeze the expected schema for comparison. A change of HQ URL or workbook may change which checkpoints the exporter selects, and the SQL writer can perform schema operations or replace existing keys. Review its behavior with the pinned deployed version before authorizing any write.

The repository's [local rehearsal](../deploy/local-testing/reporting/README.md) exercises the upstream exporter against a loopback synthetic HQ API and SQL Server. It uses the known reporting object names with synthetic SQL definitions. Staging writes stay separate from the reporting tables until the reconciliation gate passes. Before final acceptance, substitute the confirmed SQL contract and mapped job, an isolated Collectra HQ, and synthetic forms submitted from an Android emulator. Verify the actual report measures against those rows. Include representative form versions, cases and repeat rows, approvals or corrections if the export includes them, and a failed downstream write followed by replay. Keep test email and external integrations isolated.

For Azure SQL and Power BI acceptance, use existing approved isolated resources and a local or test copy of the model definitions. Verify that the model reads only the synthetic target and check the report using its existing query mode, relationships, filters and DAX definitions. Trace each approved synthetic submission from HQ to SQL readback and its expected contribution in the report. Confirm the reconciliation gate holds a rejected batch and that recovery and repeat exports contribute exactly once. Compare a closed synthetic legacy period before and after. Keep Azure SQL and model acceptance pending until these steps run against the confirmed mapping.

| Synthetic acceptance case | Required result |
| --- | --- |
| Eligible form with mapped inputs and an excluded namespace or status | The eligible contribution appears once at the expected SQL and report grain. The excluded form contributes zero. |
| Optional inputs and historical location | Mapped nulls, blank text, zero and false retain their intended meaning. An offline form retains its captured site across reassignment. A legacy form without a site remains blank. |
| Two repeat rows and an overlapping retry, where repeats are in scope | Both distinct composite keys appear once. A divergent value for an existing key holds publication. |
| A form becomes visible at the same exporter cursor as the last batch | Replay includes it once even if its server receipt timestamp is earlier. Historical totals stay unchanged. |
| A downstream write fails or writes only part of a batch | The gate holds publication and preserves the previous verified boundary. Recovery from that boundary reconciles all expected rows. |
| Closed legacy period and post-cutover dashboard window | The existing measures and filters agree with expected SQL results, including empty periods and date and site filters. Legacy totals and report bindings stay fixed. |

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
