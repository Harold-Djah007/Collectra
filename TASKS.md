# Collectra launch tasks

The confirmed official launch date is **December 31, 2026**. Check [the handover](DEVELOPMENT_HANDOVER.md) for the observed revisions and runs. Update the status alongside the evidence.

## Complete at the recorded checkpoint

- [x] Carry forward the merged location capture implementation and email branding. Preserve the verified 40-form compilation checkpoint.
- [x] Reconcile the HQ rebuild and validation-cache candidates in draft #34. Run the focused CI suite, synthetic timing, and delayed-submission/retry check.
- [x] Verify #35 at `ad41352e` with the full unit suite, lint, debug APK build, and API 29 emulator. Verify saved-form and queue preservation with synthetic data.
- [x] Publish read-only launch verification, the December 31 catch-up procedure, and the tested submission-manifest comparison in draft #36.
- [x] Verify draft #37 locally and in hosted checks. Test the pre-import project guard with matching, mismatched, and incomplete synthetic recovery archives.
- [x] Verify the #34 receiver regression at `5618bebf` using real synthetic worker reassignment and a replay of the delayed submission.
- [x] Merge the four draft heads locally for a combined check and verify the 36 production-tooling tests, deployment shell syntax, and Compose configuration.

- [x] Publish and reconcile the persistent cross-workspace handover in draft #36.
- [x] Confirm December 31, 2026 as the official launch date.
- [x] Verify the restore archive-pair preflight locally and validate the combined draft revisions with 40 production-tooling tests.
- [x] Validate the reporting runbook SQL syntax and read-only command selection locally.
- [x] Verify production HQ login reachability over HTTPS at the December 9 checkpoint.
- [x] Confirm the existing CommCare Power BI model reads Azure SQL and its latest scheduled refresh succeeded on December 9.
- [x] Verify the existing Power BI model's DirectQuery mappings for `kpi_ops`, `kpi_ops_tmp`, and `commcare_export_runs` from the model definitions.

## In progress

- [ ] Update and publish the handover and task list after each meaningful development milestone until the project is complete.

- [ ] Measure cold, unchanged, and one-edit builds end to end on an isolated HQ staging stack. Verify concurrent builds and validator failure recovery before any rollout.

## Waiting for authorized evidence or the cutover window

- [ ] Run the synthetic emulator-to-HQ queued-form, reassignment, in-place resource update, and retry rehearsal once an approved isolated HQ receiver and two location-enabled releases are reachable from the emulator. Capture results by APK version, HQ build, and synthetic submission instance ID.

- [ ] Confirm the launch time and UTC sync cutoff before scheduling cutover.

- [ ] Compare the read-only worker assignment audit with the approved roster and confirm recorded site values for authorized existing submissions.
- [ ] Verify the recent CommCare export log and the matching destination watermark and row count with approved read-only SQL access. Power BI export-log queries timed out on December 9.
- [ ] Before December 31, use approved read-only SQL access to identify the Collectra landing object and compare its data against the columns, types, keys, and filters the existing Power BI model expects. Trace an authorized existing HQ submission to SQL and capture a closed CommCare reporting period as the baseline.
- [ ] At the approved December 31 cutoff, reuse the existing semantic model and reports after validating the SQL feed mapping and rollback. Verify the same Collectra submission appears once after the next successful refresh or live query. Reconcile a closed CommCare reporting period against its baseline.
- [ ] Compare effective email settings to the approved configuration and identify the sources of any unwanted alerts. Keep mail delivery and settings unchanged during verification.
- [ ] Record the latest successful backup and scheduler status, existing off-host protection, and a full logical and BlobDB recovery rehearsal using the approved archive pair on an existing isolated recovery stack.
- [ ] Recover the previous CommCare manifest or UTC watermark, rehearse reconciliation, and obtain final device sync confirmations and write authorization.
