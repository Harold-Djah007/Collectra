# Collectra launch tasks

Target launch is January 1, 2027. Check [the handover](DEVELOPMENT_HANDOVER.md) for the observed revisions and runs. Update the status alongside the evidence.

## Complete at the recorded checkpoint

- [x] Carry forward the merged location capture implementation and email branding. Preserve the verified 40-form compilation checkpoint.
- [x] Reconcile the HQ rebuild and validation-cache candidates in draft #34. Run the focused CI suite, synthetic timing, and delayed-submission/retry check.
- [x] Verify the earlier #35 Android checkpoint with a full unit suite and an API 29 emulator using synthetic data. Add and locally verify the saved-form and queue preservation regression on the newer head.
- [x] Publish read-only launch verification and the December 31 catch-up procedure in draft #36.
- [x] Test the pre-import project guard with matching, mismatched, and incomplete synthetic recovery archives in draft #37.

## In progress

- [ ] Record the hosted Android suite and emulator conclusions for the latest #35 head. Reproduce any failure on the same revision and keep the draft open.
- [ ] Record the latest #37 hosted production validation results. Keep full application recovery separate from the archive preflight test.
- [ ] Run the synthetic emulator-to-HQ offline, reassignment, in-place resource update, and retry scenario. Capture evidence by app build and submission instance ID.
- [ ] Measure cold, unchanged, and one-edit builds end to end on an isolated HQ staging stack. Verify concurrent builds and validator failure recovery before any rollout.

## Waiting for authorized evidence or the cutover window

- [ ] Compare the read-only worker assignment audit with the approved roster and confirm recorded site values for authorized existing submissions.
- [ ] Trace the same approved submission through Azure SQL ingestion, `dbo.kpi_ops`, `dbo.kpi_ops_hori`, and Power BI. Record the refresh or query mode and preserve historical figures.
- [ ] Compare effective email settings to the approved configuration and identify the sources of any unwanted alerts. Keep mail delivery and settings unchanged during verification.
- [ ] Record the latest successful backup and scheduler status, existing off-host protection, and a full logical and BlobDB recovery rehearsal in an approved isolated environment.
- [ ] Recover the previous CommCare manifest or UTC watermark, rehearse reconciliation, and obtain the final December 31 device sync confirmations and write authorization.
