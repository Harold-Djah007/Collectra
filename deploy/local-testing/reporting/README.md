# Synthetic reporting rehearsal

This test runs the actual Dimagi Data Export Tool against a synthetic, loopback HQ Forms API and a disposable local SQL Server database. It generates its workbook at runtime using a fixture schema. The test checks incremental export, an overlapping replay, same-timestamp submissions, unchanged pre-cutover data, and site totals based on the location stored on each form. It also reproduces a rejected SQL write that reports success and advances the exporter checkpoint, then verifies recovery from the last independently reconciled boundary. The synthetic view supplies expected totals for this test. The final rehearsal uses the approved Safisana contract, Collectra HQ, emulator submissions, and the existing Power BI calculations.

The test runs the [reporting reconciliation command](../../../docs/safisana-reporting-transition.md#run-the-reporting-reconciliation-gate) against an independent source projection and SQL Server snapshots. It checks that a rejected write keeps reporting unchanged, recovery contributes exactly once, and another run leaves totals unchanged. The fixture borrows the verified names `dbo.cc_morning_checks`, `dbo.kpi_ops`, and `dbo.kpi_ops_hori`. Its schemas, dependencies and calculations are synthetic. The isolated test controls its staging and reporting database exclusively. The exact mappings, SQL definitions, and DAX remain separate acceptance checks against approved isolated targets.

Prepare an isolated Python environment and install `pytest`, `pymssql` and the candidate exporter revision. The comparison candidate is pinned for reproducibility. Confirm the version and driver used by Safisana separately.

```bash
python -m pip install pytest pymssql \
  'commcare-export @ git+https://github.com/dimagi/commcare-export.git@a8d35e0d816b1917f0c7f3878e6da15a4a24cc5c'
```

Start a fresh SQL Server Developer container with its SQL listener bound only to loopback. Point `COLLECTRA_TEST_SQL_PORT` to that dedicated published port and supply its temporary local `sa` password privately in `COLLECTRA_TEST_SQL_PASSWORD`. The test creates and removes only its randomly named database. Never forward a live database to that listener.

```bash
python -m pytest -q deploy/local-testing/reporting/test_det_sql_rehearsal.py
```

## Inventory the export workbook

Using the isolated Python environment and the DET version from the deployed job, inspect the approved `.xlsx` query offline. The command records the workbook SHA-256, DET version, sheet and output table names, API selection, repeat expression, and compiled field mappings. It fails if a sheet would make the SQL inventory incomplete. Its output may contain private workbook filters and lookup values. Keep the input and output outside Git and use the job owner's sanitized copy for collaboration.

```bash
umask 077
python deploy/local-testing/reporting/inspect_det_workbook.py "$approved_workbook" > "$private_inventory"
```

Pass `--with-organization` and `--export-root-if-no-subdocument` only if the job uses them. The inventory covers workbook sheets, including organization columns added to those sheets. Record separate user or location outputs, missing-value options, cursor settings, SQL rules, and Power BI measures from the job and reporting evidence. The command opens no HQ or SQL connection and runs no export. See the [mapping and acceptance checklist](../../../docs/safisana-reporting-transition.md#prepare-the-exact-mapping).

```bash
python -m pytest -q deploy/local-testing/reporting/test_det_workbook_inventory.py
```
