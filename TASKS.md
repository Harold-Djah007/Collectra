# Collectra launch tasks
## 2027-01-01 • 00:03 UTC reporting scope

Branch `codex/safisana-launch-runbooks`, draft #36, reviewed baseline `8b751769` (six checks passed).

- [x] Inspected all five DirectQuery partitions read-only. Scheduled refresh time cannot establish row freshness. No site filter appeared in the bagging Power Query steps.
- [x] Visible matches by original ID (112/156). Waste Intake → dbo.waste_intake 43/43, compost_tracking → dbo.compost_tracking 42/42, compost_turning → dbo.compost_turning 15/15, compost_registration → dbo.cc_compost_registration 1/1, compost_bagged → dbo.compost_bagging 11/55.
- [x] Checked all 1,357 distinct visible bagging IDs. Factory matched 11/11 and Oti 0/44 in the batch. Earlier control from Nov 1 00:00 to before Nov 30 12:00 UTC 2026 matched Factory 6/6 and Oti 0/72. The pattern predates migration. No production or model changes.
- [ ] Next, confirm intended site coverage with the report owner. Have an authorized reader compare the same cohorts in dbo.compost_bagging and inspect object filters, model security and export workbook scope. Direct SQL coverage and source attribution remain unverified. Keep the model unchanged.
- [ ] Trace a new Collectra-only ID from HQ through SQL to the report before declaring the feed operational.

## December 31 • 22:27 UTC reporting reconciliation

- [x] Read-only Power BI viewing-mode DAX matched 112 distinct HQ IDs across five relevant model tables by received_on. The other 44 belong to one site-specific bagging form and did not match any ID in the full bagging table. Visible model refresh predated the migration. This establishes partial historical coverage only. No refresh or configuration change.
- [ ] Azure portal Entra database connection denied. Verify site scope and export mapping with the authorized reporting owner, then use existing permitted SQL access to reconcile before any backfill. Verify a Collectra-origin receipt separately. Do not reimport HQ data.
- Documentation only on codex/safisana-launch-runbooks PR #36, baseline 1c83809a. All six baseline CI checks passed.

## December 31 • 22:19 UTC case reconciliation

- [x] Read-only comparison of 53 unique source cases traced from matched form links and 53 corresponding HQ details. All case IDs, owner group IDs, last submitter account references, statuses, displayed closure and modified dates matched. Nine open and 44 closed. No dedicated site fields visible. Four last submitter profiles had no selected source location and populated destination locations. Current assignments cannot establish historical site attribution.
- [ ] Source group membership page returned 403. Confirm full rosters from an authorized export and compare current sites to approved assignments. Do not infer historical GPS or rerun import. Retain separate log, backup and final sync checks.
- Documentation only on codex/safisana-launch-runbooks PR #36, baseline e4a3e3e7. Six CI checks passed on baseline.

## December 31 • 22:12 UTC live HQ reconciliation

- [x] Read-only Submission History on both platforms, all application pages, Submission Time UTC. From Nov 30 12:00 through Dec 31 15:23, all 156 distinct source form IDs were visible exactly once in Collectra with identical displayed seconds and worker labels. Eleven form labels differed only by Bagging capitalization. Full calendar range included 180 source and 190 target rows. All 180 source IDs matched. Ten target-only IDs are outside the source set. Do not replay the batch.
- [ ] Confirm R4 service outcome, byte-level XML and 53 case checks from private operator evidence. Recheck final device sync, separate off-host backup and reporting. Dashboard results do not establish those outcomes.
- Documentation only on codex/safisana-launch-runbooks PR #36, baseline d12905e9. Four CI checks passed, HQ Python quality and production assets pending at inspection.

## December 31 • 22:09 UTC source check

- [x] Read-only HQ Submission History by Submission Time for December 31 UTC returned zero. Raw Forms across six categories showed December 29 latest. No new transfer needed at check time. Branch `codex/safisana-launch-runbooks`, PR #36, baseline `9a12c29e`, five CI checks passed, HQ Python quality pending. Documentation only.
- [ ] Recheck after final device sync before access ends. Preserve any new receipts separately. Still verify R4 and off-host recovery independently.

## December 31 • 18:38:29 UTC R3 stop

- [x] CouchDB survived. Sandbox BlobDB failed on bucket creation before any live import. Error code unconfirmed. Prior PR head passed six CI checks.
- [x] PR #36 branch `codex/safisana-launch-runbooks` implementation `06a22d9b` checks the previous local log and initializes an empty loopback-only MinIO bucket before parallel workers. 59 local tests passed including simulated collision and refusal paths. VM replay pending.
- [ ] Start pinned R4 once. It requires a recognized CreateBucket collision, otherwise stop and investigate the reported code. Confirm LIVE VERIFIED 156 before signoff. Reconcile later arrivals separately.

## December 31 • 17:59:29 UTC second stop

- [x] R2 confirmed sandbox CouchDB OOM exit 137 at 1024 MiB before BlobDB or live writes. No import from either run. Prior PR head passed six checks.
- [x] PR #36 branch `codex/safisana-launch-runbooks` implementation `0c06d02f` limits the disposable CouchDB to on-demand indexing and logs memory. 57 local tests passed. Background indexing is a hypothesis. VM validation pending.
- [ ] Run pinned R3 once as collectra-december-156-r3 with --apply-after-pass. Check four memory samples and replay. If stopped, inspect phase before retrying. Require LIVE VERIFIED 156 then reconcile later arrivals and reporting.

## December 31 • rehearsal retry prepared

- [x] Operator kernel evidence at 17:07:08 UTC confirms a container memory kill of beam.smp, consistent with the later sandbox CouchDB refusal. First run stopped before live writes.
- [x] Branch `codex/safisana-launch-runbooks`, PR #36, implementation `efd28b9c`. Sandbox CouchDB limit 1024 MiB, 7 GiB host availability gate, one minute of post-load probes and longer isolated restore timeout. 56 local tests passed. Prior head CI had two passing and four pending checks at inspection.
- [ ] Run pinned retry once under collectra-december-156-r2 with --apply-after-pass on the existing VM. Verify sandbox survival and LIVE VERIFIED 156 before declaring success. No VM retry evidence yet. Reconcile later arrivals separately.

## December 31 • 17:50:39 UTC

- [x] Diagnose isolated worker lookup failure on CouchDB port 5984. Add sandbox health probes at `b4ce0e2e` on `codex/safisana-launch-runbooks`, PR #36. 54 local tests passed.
- [ ] Check Docker exit events and kernel memory evidence before retry. No production writes from this run.

## December 31 • batch through 15:23 UTC

- [x] Publish conditional HQ rehearsal/import runner on `codex/safisana-launch-runbooks` at `ff941dea`. 53 local tests passed.
- [ ] Run the isolated replay and conditional import on the existing VM. Confirm 156 original XMLs and timestamps, 53 cases, worker matches and no lost locations. No live completion evidence yet.
- [ ] Reconcile post-cutoff submissions and reporting separately. Verify off-host backup and full recovery before final signoff.

CommCare remains the official platform through the approved **December 31, 2026 cutover**. Normal Collectra operations start **January 1, 2027**. Check [the handover](DEVELOPMENT_HANDOVER.md) for the observed revisions and runs. Update the status alongside the evidence.

## Complete at the recorded checkpoint

- [x] Carry forward the merged location capture implementation and email branding. Preserve the verified 40-form compilation checkpoint.
- [x] Reconcile the HQ rebuild and validation-cache candidates in draft #34. Run the focused CI suite, synthetic timing, and delayed-submission/retry check.
- [x] Verify #35 at `ad41352e` with the full unit suite, lint, debug APK build, and API 29 emulator. Verify saved-form and queue preservation with synthetic data.
- [x] Publish read-only launch verification, the December 31 catch-up procedure, and the tested submission-manifest comparison in draft #36.
- [x] Verify draft #37 locally and in hosted checks. Test the pre-import project guard with matching, mismatched, and incomplete synthetic recovery archives.
- [x] Verify the #34 receiver regression at `5618bebf` using real synthetic worker reassignment and a replay of the delayed submission.
- [x] Merge the four draft heads locally for a combined check and verify the 36 production-tooling tests, deployment shell syntax, and Compose configuration.

- [x] Publish and reconcile the persistent cross-workspace handover in draft #36.
- [x] Confirm the December 31, 2026 cutover and January 1, 2027 start of normal operations.
- [x] Verify the restore archive-pair preflight locally and validate the combined draft revisions with 40 production-tooling tests.
- [x] Validate the reporting runbook SQL syntax and read-only command selection locally.
- [x] Verify production HQ login reachability over HTTPS at the December 9 checkpoint.
- [x] Confirm the existing CommCare Power BI model reads Azure SQL and its latest scheduled refresh succeeded on December 9.
- [x] Verify the existing Power BI model's DirectQuery mappings for `kpi_ops`, `kpi_ops_tmp`, and `commcare_export_runs` from the model definitions.
- [x] Match the observed export-log schema to Dimagi Data Export Tool and document which deployed details still need operator evidence.
- [x] Pass the synthetic DET-to-SQL Server rehearsal and reproduce silent write rejection, checkpoint advancement, and recovery via verified-boundary replay.
- [x] Implement the reporting reconciliation gate and verify that it catches both rejected synthetic SQL rows and accepts the repaired replay without duplicates.
- [x] Document authorized paths to the deployed export job and workbook and verify the scoped catalog queries with a synthetic restricted SQL account.
- [x] Record the owner-confirmed service identity and reporting database, access restrictions, and scope of the resource search.
- [x] Verify that a rejected synthetic batch leaves reporting unchanged and a reconciled batch publishes once without changing legacy totals.
- [x] Prepare the offline workbook inventory and acceptance matrix, and verify isolated replay of a late form at a tied exporter cursor.
- [x] Publish the cutover checklist, approval gates and rollback procedure for reuse of the existing reporting model.
- [x] Record the Collectra Android interface and five synthetic practice flows. Verify all five practice saves in API 29 emulator logs at `6ae069c1`.
- [x] Recheck December 31 cutover tooling and the isolated SQL reconciliation rehearsal. Record the historical migration boundary and the current Power BI refresh timestamp in the handover.
- [x] Count the two pages of visible CommCare submission IDs for the interim overlap window. Record the UTC report scope and keep the IDs private.
- [x] Compare the same UTC Submission History window on CommCare and Collectra. Record 24 shared IDs, 156 post-cutoff migration candidates and 10 Collectra-only IDs within report scope.
- [x] Add and test offline staging of source-only raw forms, verifying XML IDs and attachment fingerprints before handing the batch to isolated rehearsal.
- [x] Verify the dashboard export options and publish the operator commands for capturing the raw Collectra inventory and detecting non-normal record collisions.

## In progress

- [ ] Update and publish the handover and task list after each meaningful development milestone until the project is complete.
- [ ] Verify the last completed import in the authorized operator record. Take an interim CommCare receipt boundary and compare approved source and Collectra inventories ahead of evening final sync. Apply only after the recovery and reconciliation gates pass.

- [ ] Measure cold, unchanged, and one-edit builds end to end on an isolated HQ staging stack. Verify concurrent builds and validator failure recovery before any rollout.

## Waiting for authorized evidence or the cutover window

- [ ] Compare the approved CommCare and Collectra releases for the complete form inventory. Use an approved isolated HQ receiver to verify supervisor reopening and subsequent mobile sync with synthetic cases. No separate Azure staging environment has been verified.
- [ ] Run the synthetic emulator-to-HQ queued-form, reassignment, in-place resource update, and retry rehearsal once an approved isolated HQ receiver and two location-enabled releases are reachable from the emulator. Capture results by APK version, HQ build, and synthetic submission instance ID.

- [ ] Confirm the launch time and UTC sync cutoff before scheduling cutover.

- [ ] Compare the read-only worker assignment audit with the approved roster and confirm recorded site values for authorized existing submissions.
- [ ] Verify the recent CommCare export log and the matching destination watermark and row count with approved read-only SQL access. Power BI export-log queries timed out on December 9.
- [ ] Match the confirmed CommCare Export Tool account to its deployed job. Obtain the minimum cutover evidence from its authorized owner, including scheduler and job definition, exact workbook or versioned mapping, latest verified run and rollback boundary. Confirm SQL keys and report measures, and capture a closed CommCare reporting period as the baseline.
- [ ] Inventory the deployed workbook and match every relevant output and filter against the authorized SQL and model contract. Confirm the source receipt cutoff and exporter cursor separately before the mapped rehearsal.
- [ ] Run a synthetic Android-to-Collectra-HQ-to-SQL rehearsal using the confirmed exporter and SQL contract. Verify duplicates, failures and replays, case and repeat grain, captured location and existing Power BI calculations.
- [ ] Apply the reconciliation gate in isolation using the confirmed Safisana mapping and destination grain. Keep the prior verified boundary and hold reporting publication on mismatch.
- [ ] At the approved December 31 cutoff, reuse the existing semantic model and reports after validating the SQL feed mapping and rollback. Verify the same Collectra submission appears once after the next successful refresh or live query. Reconcile a closed CommCare reporting period against its baseline.
- [ ] Compare effective email settings to the approved configuration and identify the sources of any unwanted alerts. Keep mail delivery and settings unchanged during verification.
- [ ] Record the latest successful backup and scheduler status, existing off-host protection, and a full logical and BlobDB recovery rehearsal using the approved archive pair on an existing isolated recovery stack.
- [ ] Recover the previous CommCare manifest or UTC watermark, rehearse reconciliation, and obtain final device sync confirmations and write authorization.

- December 31 UTC, draft #36 efba9f0c. Read-only capture passed 41 local tests. Secure the temporary key and run the private capture and comparison in DEVELOPMENT_HANDOVER.md. Live records, target states, case checks and recovery rehearsal remain pending.

- December 31 UTC • #36 2a8fb2f3 proxy handling tested. Verify authenticated capture and target comparison before any import.

- #36 66e58755 date filter regression tested. Confirm live retrieval and restrict import to verified missing submissions.

- 15:23 UTC December 31 • 156 live source XMLs verified. Pending encrypted retention, target all-state inventory, case dependencies, recovery and missing-only replay. Zero imported.

- December 31 UTC, draft #36 codex/safisana-launch-runbooks c18b71ac. Operator reported successful 15:36 UTC backup with three checksum passes. November importer checks 165 entries. Preserve it. New safisana_preflight.py reads a digest-pinned snapshot and checks partitioned HQ records. 43 local tests passed, source parser verified 156 forms and 53 cases. Hosted checks pending. Next run on VM with private snapshot and independently retained digest. Review counts, states, timestamps, case chronology, side effects and isolated recovery before any writes.

- December 31 16:00 UTC • Operator confirmed 156 missing on live preflight c18b71ac, zero conflicts. Pending isolated restore/replay, metadata and case checks, missing-only import and late sync.

- December 31 UTC, draft #36 codex/safisana-launch-runbooks a6ce626d. VM operator reverified all three checksums. No recovery containers identified, 7.2 GiB available, no swap. rehearse-postgres.sh passed minimal synthetic database creation on dimagi/docker-postgresql:14 and rejected a corrupted checksum locally. Hosted CI pending. Next run against trusted 15:33 UTC backup only during low load on approved host. Stop on failure. PostgreSQL replay alone does not verify domain, blobs, HQ or the migration. No production writes.

- December 31 UTC, draft #36 codex/safisana-launch-runbooks 9150bced. Operator reported isolated PostgreSQL replay passed at 16:10:40 UTC with three non-template databases. Not a full HQ restore. December importer validated original source order offline (156 unique receipt times, 53 cases, 44 closures, no later case actions). 45 local tests passed including simulated interruption and replay. Hosted checks pending. Next run december_import.py in default plan mode from private VM snapshot parent with independent metadata digest. Verify isolated HQ and blob restore, worker and site attribution, notification isolation and exact replay before production. No live import yet.

- December 31 16:28 UTC • Draft #36 codex/safisana-launch-runbooks 01538c3c passed six checks. Operator verified importer 9150bced on Azure in plan mode. 156 missing, 0 existing, 53 cases. No writes. Check historical worker/site evidence in staged XML, never substitute current sites. Next rehearse isolated HQ/BlobDB with outbound traffic blocked, verify case and notification effects, then refresh plan before authorized missing-only import.

- December 31 UTC draft #36 codex/safisana-launch-runbooks b0563d28. Operator verified 5 of 5 worker IDs and zero missing users across 156 records. Zero Collectra location IDs. Preserve raw XML, never infer prior sites. 46 local tests passed including synthetic in-memory replay. Hosted checks pending. Run december_audit.py with original private metadata pin from the VM snapshot parent, report counts only. This does not verify HQ post-save actions, site truth or full recovery. Next use a restored isolated HQ/BlobDB target with outbound actions contained before production. No live writes.

- December 31 16:35 UTC • Draft #36 codex/safisana-launch-runbooks b3bbbf4e. Operator ran b0563d28 on staged XML. All 156 had start, end and worker fields. No recognized GPS/site hints, 0 current location links among 52 existing cases. Preserve original XML and receipt timestamps. Do not infer missing historical sites. Simulation: 156 forms, 1 create, 113 updates, 44 closures, zero repeat writes, zero production writes. Hosted CI still pending at review. Next identify approved isolated HQ target, restore matching domain and BlobDB there and exercise actual submission processing with external delivery blocked before any production write.

## December 31 • off-host recovery copy

Branch codex/safisana-launch-runbooks PR #36 implementation 87db9d4bd76822fa097ca1a6fdada99f4da4353f. Added save-recovery.ps1. Bash syntax and synthetic GPG round trip passed. Windows transfer untested. GitHub integration denied private repository creation. No archive upload or local laptop copy confirmed. Next run the pinned script from operator PowerShell and confirm the local checksum. R4 last observed in sandbox BlobDB restore. Verify migration separately and capture submissions after 15:23 UTC.
