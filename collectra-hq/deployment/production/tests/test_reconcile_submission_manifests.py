"""Exercise the catch-up comparison with synthetic inventories."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[4] / "deploy/production/reconcile-submission-manifests.py"


class SubmissionManifestReconciliationTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.path = Path(workspace.name)

    def write_manifest(self, name, rows):
        path = self.path / name
        path.write_text("instance_id,sha256\n" + "".join(f"{key},{digest * 64}\n" for key, digest in rows))
        return path

    def compare(self, source, before, *options):
        source = self.write_manifest("source.csv", source)
        before = self.write_manifest("before.csv", before)
        return subprocess.run(
            [sys.executable, SCRIPT, source, before, *options], capture_output=True, text=True, check=False,
        )

    def test_plans_delta_and_holds_divergent_records(self):
        result = self.compare(
            [("late", "a"), ("existing", "b"), ("divergent", "c")],
            [("existing", "B"), ("divergent", "d"), ("collectra-only", "e")],
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout), {
            "counts": {"source_only": 1, "equivalent": 1, "conflicting": 1, "target_only": 1},
            "needs_review": True,
        })

    def test_successful_rehearsal_and_retry(self):
        after = self.write_manifest("after.csv", [("late", "a"), ("collectra-only", "b")])
        result = self.compare([("late", "a")], [("collectra-only", "b")], "--after", after)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["counts"]["missing_after"], 0)
        retry = self.compare([("late", "a")], [("late", "a"), ("collectra-only", "b")], "--after", after)
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertEqual(json.loads(retry.stdout)["counts"]["source_only"], 0)

    def test_post_import_checks_detect_missing_changed_and_unexpected_records(self):
        after = self.write_manifest("after.csv", [("collectra-only", "d"), ("unexpected", "e")])
        result = self.compare(
            [("late", "a")], [("collectra-only", "b")], "--after", after, "--include-ids",
        )
        self.assertEqual(result.returncode, 2)
        report = json.loads(result.stdout)["instance_ids"]
        self.assertEqual(report["missing_after"], ["late"])
        self.assertEqual(report["changed_after"], ["collectra-only"])
        self.assertEqual(report["unexpected_after"], ["unexpected"])

    def test_duplicate_ids_and_invalid_fingerprints_fail_closed(self):
        for rows in ([("same", "a"), ("same", "a")], [("invalid", "g")]):
            with self.subTest(rows=rows):
                result = self.compare(rows, [])
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")

    def test_raw_exports_compare_attachment_contents_and_ignore_receipt_metadata(self):
        source = self.path / "source"
        target = self.path / "target"
        for root, attachments, receipt in (
            (source, ["photo.jpg", "form.xml"], "source-time"),
            (target, ["form.xml", "photo.jpg"], "target-time"),
        ):
            form = root / "same-id"
            form.mkdir(parents=True)
            (form / "metadata.json").write_text(json.dumps({"attachments": attachments, "received_on": receipt}))
            (form / "form.xml").write_bytes(b"<form/>")
            (form / "photo.jpg").write_bytes(b"synthetic-image")

        command = [sys.executable, SCRIPT, "--raw-exports", source, target]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["counts"]["equivalent"], 1)

        photo = target / "same-id" / "photo.jpg"
        photo.write_bytes(b"different-image")
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["counts"]["conflicting"], 1)

        photo.unlink()
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")

    def test_staging_copies_only_missing_forms_with_attachments_and_preserves_inputs(self):
        source, target, batch = (self.path / name for name in ("source", "target", "batch"))
        for root, form_ids in ((source, ("shared", "missing")), (target, ("shared", "target-only"))):
            for form_id in form_ids:
                form = root / form_id
                form.mkdir(parents=True)
                (form / "metadata.json").write_text('{"attachments": ["photo.jpg"]}', encoding="utf-8")
                (form / "form.xml").write_text(
                    f'<data><meta xmlns="http://openrosa.org/jr/xforms"><instanceID>uuid:{form_id}'
                    '</instanceID></meta></data>', encoding="utf-8",
                )
                (form / "photo.jpg").write_bytes(b"synthetic-photo")

        command = [sys.executable, SCRIPT, "--raw-exports", source, target, "--stage-source-only", batch]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["staged_count"], 1)
        staged = batch / "missing"
        self.assertEqual(list(batch.iterdir()), [staged])
        for entry in staged.iterdir():
            self.assertEqual(entry.read_bytes(), (source / "missing" / entry.name).read_bytes())
        self.assertEqual({entry.name for entry in target.iterdir()}, {"shared", "target-only"})

        repeat = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(repeat.returncode, 1, repeat.stderr)
        self.assertTrue(staged.is_dir())

        next_batch = self.path / "next-batch"
        command[-1] = next_batch
        (source / "missing" / "form.xml").write_text(
            "<data><meta><instanceID>wrong</instanceID></meta></data>", encoding="utf-8",
        )
        invalid = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(invalid.returncode, 1, invalid.stderr)
        self.assertIn("XML instance ID differs", invalid.stderr)
        self.assertFalse(next_batch.exists())

        (source / "shared" / "photo.jpg").write_bytes(b"different-photo")
        conflict = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(conflict.returncode, 2, conflict.stderr)
        self.assertFalse(next_batch.exists())

    def compare_reporting(self, source, before, after, *options):
        paths = [self.path / f"{name}.jsonl" for name in ("source", "before", "after")]
        for path, rows in zip(paths, (source, before, after)):
            path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return subprocess.run(
            [sys.executable, SCRIPT, "--reporting-rows", *paths[:2], "--after", paths[2], *options],
            capture_output=True, text=True, check=False,
        )

    def test_reporting_compares_composite_keys_and_canonical_field_order(self):
        key = ["dbo.repeats", "form-1", "repeat-1"]
        row = {"key": key, "values": {"site": None, "quantity": 3}}
        second = {"key": [*key[:2], "repeat-2"], "values": {"site": "A", "quantity": 1}}
        reordered = {"key": key, "values": {"quantity": 3, "site": None}}
        result = self.compare_reporting([row, second], [], [second, reordered])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["counts"]["source_only"], 2)

    def test_reporting_holds_wrong_values_missing_keys_and_unexpected_rows(self):
        existing = {"key": ["dbo.forms", "protected"], "values": {"site": None}}
        missing = {"key": ["dbo.forms", "missing"], "values": {"site": "site-a"}}
        before_change = {"key": ["dbo.forms", "changed"], "values": {"quantity": 1}}
        after_change = {**before_change, "values": {"quantity": True}}
        changed = {**existing, "values": {"site": ""}}
        unexpected = {"key": ["dbo.forms", "unexpected"], "values": {"site": None}}
        result = self.compare_reporting([missing, before_change], [existing], [changed, unexpected, after_change])
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "counts": {"source_only": 2, "equivalent": 0, "conflicting": 0, "target_only": 1,
                       "missing_after": 1, "unexpected_after": 1, "changed_after": 2},
            "needs_review": True,
        })

    def test_reporting_overlap_holds_source_conflict_and_rejects_duplicate_keys(self):
        before = {"key": ["dbo.forms", "protected"], "values": {"site": "old"}}
        source = {**before, "values": {"site": "new"}}
        result = self.compare_reporting([source], [before], [before], "--include-ids")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout)["logical_keys"]["conflicting"], [before["key"]])

        result = self.compare_reporting([source], [before], [before, before])
        self.assertEqual(result.returncode, 1)
        self.assertIn("duplicate logical key", result.stderr)
        self.assertNotIn("protected", result.stderr)

    def test_reporting_requires_readback_and_rejects_noncanonical_input(self):
        source = self.path / "source.jsonl"
        before = self.path / "before.jsonl"
        after = self.path / "after.jsonl"
        before.write_text("")
        after.write_text("")
        command = [sys.executable, SCRIPT, "--reporting-rows", source, before]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(result.stdout)
        for line in (
            '{"key":["dbo.forms","fixture"],"values":{"site":"A","site":"B"}}',
            '{"key":["dbo.forms","fixture"],"values":{"quantity":1.1}}',
        ):
            source.write_text(line + "\n")
            result = subprocess.run(command + ["--after", after], capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(result.stdout)
