"""Check the restore project gate with synthetic archives and a Docker stub."""
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[4] / "deploy/production/restore-domain.sh"


@unittest.skipUnless(os.name == "posix", "Requires Bash and native archive tools")
class RestoreArchiveDomainTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.script = self.root / SCRIPT.name
        shutil.copyfile(SCRIPT, self.script)

        backup_root = self.root / "backups"
        self.backup = backup_root / "safisana-fixture"
        self.backup.mkdir(parents=True)
        (self.root / ".env").write_text(f"COLLECTRA_BACKUP_DIR={backup_root}\n")
        self.domain_archive = self.backup / "data-dump-safisana-fixture.zip"

        blob_archive = self.backup / "fixture-safisana-blobs.tar.gz"
        with tarfile.open(blob_archive, "w:gz"):
            pass
        digest = hashlib.sha256(blob_archive.read_bytes()).hexdigest()
        (self.backup / "BLOB_SHA256SUMS").write_text(f"{digest}  {blob_archive.name}\n")

        binary = self.root / "bin"
        binary.mkdir()
        docker = binary / "docker"
        docker.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >>"$RESTORE_LOG"\n')
        docker.chmod(0o700)
        self.log = self.root / "docker.log"
        self.env = {
            **os.environ,
            "PATH": f"{binary}:{os.environ['PATH']}",
            "COLLECTRA_RESTORE_CONFIRM": "safisana",
            "RESTORE_LOG": str(self.log),
        }

    def run_restore(self, archive_project):
        with zipfile.ZipFile(self.domain_archive, "w") as archive:
            if archive_project is not None:
                domain = json.dumps({"name": archive_project}).encode()
                archive.writestr("domain.gz", gzip.compress(domain))
        return subprocess.run(
            ["bash", str(self.script), "safisana", str(self.domain_archive)],
            capture_output=True, text=True, env=self.env, check=False,
        )

    def test_matching_project_with_historical_blob_checksum_reaches_restore(self):
        result = self.run_restore("safisana")
        self.assertEqual(result.returncode, 0, result.stderr)
        commands = self.log.read_text().splitlines()
        self.assertEqual(len(commands), 3)
        self.assertIn("run_blob_import", commands[0])
        self.assertIn("load_domain_data", commands[1])
        self.assertIn("ptop_preindex --reset", commands[2])

    def test_mismatched_archive_project_stops_before_blob_import(self):
        result = self.run_restore("other-project")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not match the confirmed restore domain", result.stderr)
        self.assertFalse(self.log.exists())

    def test_missing_project_member_stops_before_blob_import(self):
        result = self.run_restore(None)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("exactly one domain.gz member", result.stderr)
        self.assertFalse(self.log.exists())
