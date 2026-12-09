#!/usr/bin/env python3
"""Compare approved form fingerprints without connecting to either system."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

HEADER = ["instance_id", "sha256"]
SHA256 = re.compile(r"[a-fA-F0-9]{64}")


def read_manifest(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows, None) != HEADER:
            raise ValueError(f"{path}: expected instance_id,sha256 header")
        manifest = {}
        for row in rows:
            if len(row) != 2 or not row[0] or row[0].strip() != row[0] or not SHA256.fullmatch(row[1]):
                raise ValueError(f"{path}: invalid instance ID or fingerprint at line {rows.line_num}")
            instance_id, fingerprint = row
            if instance_id in manifest:
                raise ValueError(f"{path}: duplicate instance ID at line {rows.line_num}")
            manifest[instance_id] = fingerprint.lower()
    return manifest


def read_raw_export(path):
    manifest = {}
    for form in path.iterdir():
        metadata = form / "metadata.json"
        if form.is_symlink() or not form.is_dir() or metadata.is_symlink() or not metadata.is_file():
            raise ValueError(f"{path}: each entry must be a form directory with metadata.json")
        data = json.loads(metadata.read_text(encoding="utf-8"))
        attachments = data.get("attachments") if isinstance(data, dict) else None
        if not isinstance(attachments, list) or any(
            not isinstance(name, str) or not name or Path(name).name != name
            or name in {".", "..", "metadata.json"} for name in attachments
        ):
            raise ValueError(f"{path}: invalid attachment list")
        names = set(attachments)
        if len(names) != len(attachments):
            raise ValueError(f"{path}: duplicate attachment name")
        names.add("form.xml")
        if {entry.name for entry in form.iterdir()} != names | {"metadata.json"}:
            raise ValueError(f"{path}: attachment or form XML inventory does not match metadata")

        fingerprints = {}
        for name in sorted(names):
            attachment = form / name
            if attachment.is_symlink() or not attachment.is_file():
                raise ValueError(f"{path}: form XML and attachments must be regular files")
            digest = hashlib.sha256()
            with attachment.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            fingerprints[name] = digest.hexdigest()
        fingerprint_json = json.dumps(fingerprints, separators=(",", ":"), sort_keys=True)
        manifest[form.name] = hashlib.sha256(fingerprint_json.encode()).hexdigest()
    return manifest


def reconcile(source, before, after=None):
    shared = source.keys() & before.keys()
    missing = source.keys() - before.keys()
    conflicts = {key for key in shared if source[key] != before[key]}
    details = {
        "source_only": sorted(missing),
        "equivalent": sorted(shared - conflicts),
        "conflicting": sorted(conflicts),
        "target_only": sorted(before.keys() - source.keys()),
    }

    if after is not None:
        expected = {**before, **{key: source[key] for key in missing}}
        details.update({
            "missing_after": sorted(expected.keys() - after.keys()),
            "unexpected_after": sorted(after.keys() - expected.keys()),
            "changed_after": sorted(key for key in expected.keys() & after.keys() if expected[key] != after[key]),
        })

    discrepancies = any(details.get(name) for name in ("missing_after", "unexpected_after", "changed_after"))
    return details, bool(conflicts or discrepancies)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Approved source delta")
    parser.add_argument("before", type=Path, help="Complete target inventory at the start of the write window")
    parser.add_argument("--after", type=Path, help="Complete target inventory after the import")
    parser.add_argument("--raw-exports", action="store_true", help="Compare directories from export_domain_forms_raw")
    parser.add_argument("--include-ids", action="store_true", help="Include instance IDs in the private report")
    args = parser.parse_args()
    read = read_raw_export if args.raw_exports else read_manifest
    try:
        source = read(args.source)
        before = read(args.before)
        after = read(args.after) if args.after else None
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"Invalid manifest: {error}\n")

    details, needs_review = reconcile(source, before, after)
    report = {"counts": {name: len(ids) for name, ids in details.items()}, "needs_review": needs_review}
    if args.include_ids:
        report["instance_ids"] = details
    print(json.dumps(report, indent=2))
    return 2 if needs_review else 0


if __name__ == "__main__":
    raise SystemExit(main())
