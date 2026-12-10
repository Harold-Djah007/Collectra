"""Run the real Data Export Tool against synthetic HQ API responses and local SQL Server."""

import json
import os
import subprocess
import sys
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest


ROWS = [
    ("legacy", "2026-12-31T17:00:00", 10, None),
    ("queued-before-reassignment", "2027-01-01T08:00:00", 20, "site-a"),
    ("new-after-reassignment", "2027-01-01T08:00:00", 30, "site-b"),
]
RECONCILE = Path(__file__).resolve().parents[2] / "production/reconcile-submission-manifests.py"


def reporting_rows(path, rows):
    with path.open("w", encoding="utf-8") as stream:
        for instance_id, received_on, units, site in rows:
            row = {
                "key": ["dbo.rehearsal_forms", instance_id],
                "values": {"received_on": received_on, "units": units, "recorded_site": site},
            }
            stream.write(json.dumps(row) + "\n")
    return path


def form_document(row):
    instance_id, indexed_on, units, site = row
    meta = {"instanceID": instance_id}
    if site is not None:
        meta["collectra_location_id"] = site
    return {
        "id": instance_id,
        "received_on": indexed_on,
        "indexed_on": indexed_on,
        "form": {"meta": meta, "units": units},
    }


@contextmanager
def serve_forms(forms):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            request = urlsplit(self.path)
            if request.path != "/a/synthetic/api/v0.5/form/":
                self.send_error(404)
                return
            if self.headers.get("Authorization") != "apikey synthetic:fixture-key":
                self.send_error(401)
                return
            params = parse_qs(request.query)
            requests.append(params)
            lower = params.get("indexed_on_start", [""])[0]
            upper = params.get("indexed_on_end", ["9999"])[0]
            objects = [row for row in forms if lower <= row["indexed_on"] <= upper]
            result = json.dumps({"meta": {"next": None}, "objects": objects}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(result)

        def log_message(self, _format, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests
        finally:
            server.shutdown()
            thread.join()


def test_det_replay_preserves_history_and_captured_site(tmp_path):
    port = os.environ.get("COLLECTRA_TEST_SQL_PORT")
    if not port:
        pytest.skip("Set COLLECTRA_TEST_SQL_PORT to a dedicated local SQL Server container")

    from commcare_export.cli import main
    from openpyxl import Workbook
    from sqlalchemy import URL, create_engine, text

    # Run only against a disposable database on an explicitly selected loopback listener.
    database = f"collectra_rehearsal_{uuid4().hex}"
    admin_url = URL.create(
        "mssql+pymssql", host="127.0.0.1", port=int(port), database="master",
        username="sa", password=os.environ["COLLECTRA_TEST_SQL_PASSWORD"],
    )
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    target_url = admin_url.set(database=database)
    target = create_engine(target_url)

    query = tmp_path / "synthetic-forms.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "rehearsal_forms"
    sheet.append(["Data Source", "Field", "Source Field", "Data Type"])
    sheet.append(["form", "id", "id", None])
    sheet.append([None, "received_on", "received_on", None])
    sheet.append([None, "units", "form.units", "integer"])
    sheet.append([None, "recorded_site", "form.meta.collectra_location_id", None])
    workbook.save(query)

    forms = [form_document(ROWS[0])]
    with admin.connect() as connection:
        connection.exec_driver_sql(f"CREATE DATABASE [{database}]")
    try:
        with target.begin() as connection:
            # Reuse known object names for the reporting surface. This disposable
            # schema and its calculations are fixtures, independent of deployment.
            for table in ("rehearsal_forms", "cc_morning_checks"):
                connection.exec_driver_sql(
                    f"CREATE TABLE dbo.{table} ("
                    "id NVARCHAR(255) NOT NULL PRIMARY KEY, received_on NVARCHAR(900), "
                    "units INT, recorded_site NVARCHAR(900))"
                )
            connection.execute(text(
                "INSERT INTO dbo.cc_morning_checks (id, received_on, units, recorded_site) "
                "VALUES (:id, :received_on, :units, :recorded_site)"
            ), dict(zip(("id", "received_on", "units", "recorded_site"), ROWS[0])))
            connection.exec_driver_sql(
                "CREATE VIEW dbo.kpi_ops AS "
                "SELECT LEFT(received_on, 10) AS report_day, recorded_site, "
                "SUM(units) AS units, COUNT_BIG(*) AS form_count "
                "FROM dbo.cc_morning_checks GROUP BY LEFT(received_on, 10), recorded_site"
            )
            connection.exec_driver_sql(
                "CREATE VIEW dbo.kpi_ops_hori AS "
                "SELECT report_day, SUM(units) AS units, SUM(form_count) AS form_count "
                "FROM dbo.kpi_ops GROUP BY report_day"
            )
        with serve_forms(forms) as (source, requests):
            def export(*boundary):
                arguments = [
                    "--query", str(query),
                    "--commcare-hq", source,
                    "--api-version", "0.5",
                    "--project", "synthetic",
                    "--username", "synthetic",
                    "--password", "fixture-key",
                    "--auth-mode", "apikey",
                    "--no-logfile",
                    "--strict-types",
                    "--output-format", "sql",
                    "--output", target_url.render_as_string(hide_password=False),
                    *boundary,
                ]
                with pytest.raises(SystemExit) as completed:
                    main(arguments)
                return completed.value.code

            def snapshot():
                with target.connect() as connection:
                    return [tuple(row) for row in connection.execute(text(
                        "SELECT id, received_on, units, recorded_site FROM dbo.rehearsal_forms ORDER BY id"
                    ))]

            def reconcile_staging():
                after = reporting_rows(tmp_path / "sql-after.jsonl", snapshot())
                result = subprocess.run(
                    [sys.executable, RECONCILE, "--reporting-rows", source_manifest,
                     before_manifest, "--after", after],
                    capture_output=True, text=True, check=False,
                )
                assert result.stdout, result.stderr
                return result.returncode, json.loads(result.stdout)

            def report_totals():
                with target.connect() as connection:
                    by_site = connection.exec_driver_sql(
                        "SELECT report_day, recorded_site, units, form_count FROM dbo.kpi_ops"
                    )
                    site_totals = {tuple(row) for row in by_site}
                    by_day = connection.exec_driver_sql(
                        "SELECT report_day, units, form_count FROM dbo.kpi_ops_hori"
                    )
                    return site_totals, {tuple(row) for row in by_day}

            def publish_rehearsal_batch():
                status, report = reconcile_staging()
                if status == 0:
                    with target.begin() as connection:
                        connection.exec_driver_sql(
                            "INSERT dbo.cc_morning_checks (id, received_on, units, recorded_site) "
                            "SELECT s.id, s.received_on, s.units, s.recorded_site "
                            "FROM dbo.rehearsal_forms AS s "
                            "WHERE NOT EXISTS (SELECT 1 FROM dbo.cc_morning_checks AS r WHERE r.id = s.id)"
                        )
                return status, report

            assert export() == 0
            assert snapshot() == [ROWS[0]]
            legacy_totals = ({("2026-12-31", None, 10, 1)}, {("2026-12-31", 10, 1)})
            assert report_totals() == legacy_totals
            source_manifest = reporting_rows(tmp_path / "source.jsonl", ROWS[1:])
            before_manifest = reporting_rows(tmp_path / "sql-before.jsonl", snapshot())
            forms.extend(form_document(row) for row in ROWS[1:])
            with target.begin() as connection:
                connection.exec_driver_sql(
                    "ALTER TABLE dbo.rehearsal_forms ADD CONSTRAINT fixture_reject_new_rows "
                    "CHECK (units <= 10)"
                )
            # DET's SQL Server writer can treat a CHECK error as a duplicate and
            # update zero rows. The manifest must be reconciled independently.
            assert export() == 0
            assert requests[-1]["indexed_on_start"] == [ROWS[0][1]]
            assert snapshot() == [ROWS[0]]
            status, report = publish_rehearsal_batch()
            assert status == 2
            assert report["counts"]["missing_after"] == 2
            assert report_totals() == legacy_totals
            with target.connect() as connection:
                checkpoint = connection.execute(text(
                    "SELECT MAX(since_param) FROM dbo.commcare_export_runs"
                )).scalar_one()
            assert checkpoint == ROWS[1][1]
            with target.begin() as connection:
                connection.exec_driver_sql(
                    "ALTER TABLE dbo.rehearsal_forms DROP CONSTRAINT fixture_reject_new_rows"
                )

            # Recover from the last independently verified boundary, rather
            # than trusting the exporter's checkpoint after the rejected write.
            assert export("--since", ROWS[0][1]) == 0
            assert requests[-1]["indexed_on_start"] == [ROWS[0][1]]
            expected = sorted(ROWS)
            assert snapshot() == expected
            assert report_totals() == legacy_totals
            status, report = publish_rehearsal_batch()
            assert status == 0
            assert not report["needs_review"]
            expected_totals = (
                legacy_totals[0] | {("2027-01-01", "site-a", 20, 1), ("2027-01-01", "site-b", 30, 1)},
                legacy_totals[1] | {("2027-01-01", 50, 2)},
            )
            assert report_totals() == expected_totals

            assert export("--since", ROWS[1][1]) == 0
            assert requests[-1]["indexed_on_start"] == [ROWS[1][1]]
            assert snapshot() == expected
            assert publish_rehearsal_batch()[0] == 0
            assert report_totals() == expected_totals

            # This form becomes visible later with the same indexed-on cursor.
            # Its earlier receipt time must not exclude it from the indexed replay.
            late = ("late-at-index-boundary", "2027-01-01T07:59:00", 7, "site-a")
            forms.append({**form_document(late), "indexed_on": ROWS[1][1]})
            source_manifest = reporting_rows(tmp_path / "source-with-late.jsonl", [*ROWS[1:], late])
            assert export("--since", ROWS[1][1]) == 0
            assert requests[-1]["indexed_on_start"] == [ROWS[1][1]]
            assert snapshot() == sorted([*ROWS, late])
            assert report_totals() == expected_totals
            assert publish_rehearsal_batch()[0] == 0
            with_late = (
                legacy_totals[0] | {("2027-01-01", "site-a", 27, 2), ("2027-01-01", "site-b", 30, 1)},
                legacy_totals[1] | {("2027-01-01", 57, 3)},
            )
            assert report_totals() == with_late
            assert export("--since", ROWS[1][1]) == 0
            assert publish_rehearsal_batch()[0] == 0
            assert report_totals() == with_late
    finally:
        target.dispose()
        with admin.connect() as connection:
            connection.exec_driver_sql(f"ALTER DATABASE [{database}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
            connection.exec_driver_sql(f"DROP DATABASE [{database}]")
        admin.dispose()
